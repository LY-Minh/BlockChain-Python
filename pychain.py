import hashlib
import json
from time import time
from uuid import uuid4
from urllib.parse import urlparse
from flask import Flask, jsonify, request, render_template
import requests


class Pychain:
    def __init__(self):
        self.chain = []
        self.current_records = [] 
        self.nodes = set()           
        self.new_block(previous_hash='1', proof=100) ##create the genesis block

    def register_node(self, address):
    
        #Add a new node to the list of nodes
        #param Address of node. Eg. 'http://127.0.0.1:5000'
        parsed_url = urlparse(address)
        node_netloc = parsed_url.netloc if parsed_url.netloc else parsed_url.path
        
        if node_netloc in self.nodes:
            return False # We already know this guy
            
        self.nodes.add(node_netloc)
        return True # New entity inside the network

    def valid_chain(self, chain):
        # Determine if a given blockchain is valid
        last_block = chain[0]
        current_index = 1

        while current_index < len(chain):
            block = chain[current_index]
            # Check that the hash of the block is correct
            if block['previous_hash'] != self.hash(last_block):
                return False

            # Check that the Proof of Work is correct
            if not self.valid_proof(last_block['proof'], block['proof']):
                return False

            last_block = block
            current_index += 1

        return True

    def resolve_conflicts(self):
        # Consensus Algorithm: Resolves conflicts by replacing our chain with the longest one in the network.
        # return True if our chain was replaced, False if not
        neighbors = self.nodes
        new_chain = None

        # We're only looking for chains longer than ours
        max_length = len(self.chain)

        # Grab and verify the chains from all the nodes in our network
        for node in neighbors:
            try:
                response = requests.get(f'http://{node}/chain')

                if response.status_code == 200:
                    length = response.json()['length']
                    chain = response.json()['chain']

                    # Check if the length is longer and the chain is valid
                    if length > max_length and self.valid_chain(chain):
                        max_length = length
                        new_chain = chain
            except requests.exceptions.RequestException:
                continue 

        # Replace our chain if we discovered a new, valid chain longer than ours
        if new_chain:
            self.chain = new_chain
            return True

        return False

    def new_block(self, proof, previous_hash=None):
        block = {
            'index': len(self.chain) + 1,
            'timestamp': time(),
            'transactions': self.current_records, 
            'proof': proof,
            'previous_hash': previous_hash or self.hash(self.chain[-1]),
        }
        self.current_records = [] # Reset the current list of records
        self.chain.append(block)
        return block

    def new_record(self, student_id, degree_hash, university_id):
        record = {
            'student_id': student_id,
            'degree_hash': degree_hash,
            'university_id': university_id,
            'timestamp': time(),
        }
        self.current_records.append(record)
        return self.last_block['index'] + 1

    @property
    def last_block(self):
        return self.chain[-1]

    @staticmethod
    def hash(block):
        block_string = json.dumps(block, sort_keys=True).encode()
        return hashlib.sha256(block_string).hexdigest()

    def proof_of_work(self, last_proof):
        proof = 0
        while self.valid_proof(last_proof, proof) is False:
            proof += 1
        return proof

    @staticmethod
    def valid_proof(last_proof, proof):
        guess = f'{last_proof}{proof}'.encode()
        guess_hash = hashlib.sha256(guess).hexdigest()
        return guess_hash[:4] == "0000"

# Instantiate our Node
app = Flask(__name__)
node_identifier = str(uuid4()).replace('-', '')
blockchain = Pychain()

@app.route('/')
def index():
    return render_template('index.html')
# Using the record to create a new block
@app.route('/mine', methods=['GET'])
def mine():
    last_block = blockchain.last_block
    last_proof = last_block['proof']
    proof = blockchain.proof_of_work(last_proof)


    previous_hash = blockchain.hash(last_block)
    block = blockchain.new_block(proof, previous_hash)

    response = {
        'message': "New Block Forged",
        'index': block['index'],
        'transactions': block['transactions'],
        'proof': block['proof'],
        'previous_hash': block['previous_hash'],
    }
    return jsonify(response), 200
# Create a new degree record but does not mine(Add) as a block yet
@app.route('/records/new', methods=['POST'])
def new_record():
    values = request.get_json()

    # Check that the required fields are in the POST'ed data
    required = ['student_id', 'degree_hash', 'university_id']
    if not all(k in values for k in required):
        return 'Missing values', 400

    index = blockchain.new_record(values['student_id'], values['degree_hash'], values['university_id'])

    response = {'message': f'Degree record will be added to Block {index}'}
    return jsonify(response), 201
# Show all the chain inside a node(blockchain)
@app.route('/chain', methods=['GET'])
def full_chain():
    response = {
        'chain': blockchain.chain,
        'length': len(blockchain.chain),
    }
    return jsonify(response), 200

# Consensus endpoints
@app.route('/nodes/register', methods=['POST'])
def register_nodes():
    values = request.get_json()
    nodes = values.get('nodes')
    
    if nodes is None:
        return "Error: Please supply a valid list of nodes", 400

    # 1. Identify Myself (The Handshake Sender)
    my_port = app.config.get('port') or 5000
    my_address = f"http://127.0.0.1:{my_port}"
    for node in nodes:
        # 2. Add the new node to my list
        is_new_node = blockchain.register_node(node)
        
        # 3. If they are new, introduce myself to them (The Handshake)
        if is_new_node:
            try:
                # Don't handshake with yourself
                if str(my_port) not in node: 
                    print(f"Handshaking with {node}...")
                    requests.post(
                        f'{node}/nodes/register', 
                        json={'nodes': [my_address]},
                        timeout=1 # Don't wait forever
                    )
            except:
                print(f"Failed to handshake with {node}")

    response = {
        'message': 'New nodes have been added',
        'total_nodes': list(blockchain.nodes),
    }
    return jsonify(response), 201
# Get the longest chain from the network
@app.route('/nodes/resolve', methods=['GET'])
def consensus():
    replaced = blockchain.resolve_conflicts()

    if replaced:
        response = {
            'message': 'Our chain was replaced',
            'new_chain': blockchain.chain
        }
    else:
        response = {
            'message': 'Our chain is authoritative',
            'chain': blockchain.chain
        }
    return jsonify(response), 200

if __name__ == '__main__':
    from sys import argv
    if len(argv) > 1:
        port = int(argv[1])
    else:
        port = 5000
    app.config['port'] = port   
    app.run(host='0.0.0.0', port=port)
    if len(argv) > 2:
        anchor_node = argv[2] # e.g., "http://localhost:5000"
        print(f"Auto-joining network via anchor: {anchor_node}...")  ##default network anchor
        # We try to register ourselves with the anchor immediately
        try:
            my_address = f"http://127.0.0.1:{port}"
            requests.post(
                f'{anchor_node}/nodes/register', 
                json={'nodes': [my_address]},
                timeout=2
            )
            print("Successfully joined the network!")
        except:
            print(f"Could not connect to anchor node {anchor_node}.")

    print(f"Starting Node on Port {port}...")
    app.run(host='0.0.0.0', port=port)
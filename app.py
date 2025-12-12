from flask import Flask, render_template, request, redirect, url_for, jsonify
import csv
import time
import os
import heapq
from datetime import datetime, timedelta

app = Flask(__name__)

DATA_DIR = 'data'
DONORS_FILE = os.path.join(DATA_DIR, 'donors.txt')
INVENTORY_FILE = os.path.join(DATA_DIR, 'inventory.txt')
TRANSACTIONS_FILE = os.path.join(DATA_DIR, 'transactions.txt')
PATIENTS_FILE = os.path.join(DATA_DIR, 'patients.txt')


# ---------- Priority Queue for Patients ----------

class PatientQueue:
    def __init__(self):
        self.heap = []
        self.counter = 0  # For tie-breaking when urgencies are equal
    
    def enqueue(self, patient):
        """Add patient to priority queue with deadline scheduling (EDF - Earliest Deadline First)"""
        # Priority: (urgency, deadline_timestamp, counter)
        # Lower urgency = higher priority (1=Critical, 2=Urgent, 3=Normal)
        # Earlier deadline = higher priority
        # Counter for FIFO when urgencies and deadlines are equal
        deadline = patient.get('deadline', float('inf'))
        heapq.heappush(self.heap, (patient['urgency'], deadline, self.counter, patient))
        self.counter += 1
    
    def dequeue(self):
        """Remove and return most critical patient"""
        if self.heap:
            return heapq.heappop(self.heap)[3]  # Return patient data (index 3 now)
        return None
    
    def peek(self):
        """View most critical patient without removing"""
        if self.heap:
            return self.heap[0][3]  # Patient data at index 3
        return None
    
    def get_all(self):
        """Get all patients sorted by priority (urgency, deadline, arrival order)"""
        return [item[3] for item in sorted(self.heap)]
    
    def size(self):
        return len(self.heap)
    
    def is_empty(self):
        return len(self.heap) == 0

# Global patient queue
patient_queue = PatientQueue()


# ---------- Blood Compatibility Logic ----------

BLOOD_COMPATIBILITY = {
    'O-': ['O-', 'O+', 'A-', 'A+', 'B-', 'B+', 'AB-', 'AB+'],
    'O+': ['O+', 'A+', 'B+', 'AB+'],
    'A-': ['A-', 'A+', 'AB-', 'AB+'],
    'A+': ['A+', 'AB+'],
    'B-': ['B-', 'B+', 'AB-', 'AB+'],
    'B+': ['B+', 'AB+'],
    'AB-': ['AB-', 'AB+'],
    'AB+': ['AB+']
}

def check_compatibility(donor_blood, patient_blood):
    """Check if donor blood type is compatible with patient blood type"""
    if donor_blood in BLOOD_COMPATIBILITY:
        return patient_blood in BLOOD_COMPATIBILITY[donor_blood]
    return False


# ---------- Helper Functions ----------

def read_csv(file_path):
    """Read data file - handles comma-separated format and skips comments"""
    if not os.path.exists(file_path):
        return []
    with open(file_path, 'r') as f:
        lines = [line.strip() for line in f if line.strip() and not line.startswith('#')]
        data = [line.split(',') for line in lines]
    return data


def write_csv(file_path, rows):
    with open(file_path, 'w') as f:
        for row in rows:
            f.write(','.join(map(str, row)) + '\n')


# ---------- Routes ----------

@app.route('/')
def index():
    donors = read_csv(DONORS_FILE)
    inventory = read_csv(INVENTORY_FILE)
    transactions = read_csv(TRANSACTIONS_FILE)
    patients_count = patient_queue.size()
    return render_template('index.html', donors=len(donors),
                           inventory=inventory, transactions=transactions[-5:],
                           patients_count=patients_count)


# ---------- Donor Management ----------

@app.route('/donors')
def donors():
    donors = read_csv(DONORS_FILE)
    search_query = request.args.get('search', '').lower()
    search_type = request.args.get('search_type', 'all')
    
    if search_query:
        filtered_donors = []
        for donor in donors:
            if search_type == 'id' and search_query in donor[0].lower():
                filtered_donors.append(donor)
            elif search_type == 'name' and search_query in donor[1].lower():
                filtered_donors.append(donor)
            elif search_type == 'blood' and search_query in donor[2].lower():
                filtered_donors.append(donor)
            elif search_type == 'all' and (
                search_query in donor[0].lower() or
                search_query in donor[1].lower() or
                search_query in donor[2].lower()
            ):
                filtered_donors.append(donor)
        
        return render_template('donors.html', donors=filtered_donors, 
                             search_query=search_query, search_type=search_type)
    
    return render_template('donors.html', donors=donors, 
                         search_query='', search_type='all')


@app.route('/add_donor', methods=['POST'])
def add_donor():
    donor_id = request.form['id']
    name = request.form['name']
    blood_group = request.form['blood_group']
    age = request.form['age']
    phone = request.form['phone']
    new_entry = [donor_id, name, blood_group, age, phone]

    donors = read_csv(DONORS_FILE)
    donors.append(new_entry)
    write_csv(DONORS_FILE, donors)
    return redirect(url_for('donors'))


@app.route('/delete_donor/<donor_id>', methods=['POST'])
def delete_donor(donor_id):
    donors = read_csv(DONORS_FILE)
    donors = [donor for donor in donors if donor[0] != donor_id]
    write_csv(DONORS_FILE, donors)
    return redirect(url_for('donors'))


# ---------- Inventory ----------

@app.route('/inventory')
def inventory():
    inventory = read_csv(INVENTORY_FILE)
    return render_template('inventory.html', inventory=inventory)


# ---------- Transactions ----------

@app.route('/transactions')
def transactions():
    transactions = read_csv(TRANSACTIONS_FILE)
    donors = read_csv(DONORS_FILE)
    
    # Load all patients from queue for reference
    all_patients = patient_queue.get_all()
    
    return render_template('transactions.html', 
                          transactions=transactions,
                          donors=donors,
                          patients=all_patients)


@app.route('/add_transaction', methods=['POST'])
def add_transaction():
    action = request.form['action']
    donor_id = request.form['donor_id']
    blood_group = request.form['blood_group']
    quantity = int(request.form['quantity'])
    timestamp = time.ctime()

    # log transaction
    transactions = read_csv(TRANSACTIONS_FILE)
    transactions.append([action, donor_id, blood_group, str(quantity), timestamp])
    write_csv(TRANSACTIONS_FILE, transactions)

    # update inventory
    inventory = read_csv(INVENTORY_FILE)
    for row in inventory:
        if row[0] == blood_group:
            current = int(row[1])
            if action.lower() == 'donation':
                row[1] = str(current + quantity)
            elif action.lower() == 'issue':
                row[1] = str(max(0, current - quantity))
    write_csv(INVENTORY_FILE, inventory)

    return redirect(url_for('transactions'))


# ---------- Patient Management with Priority Queue ----------

@app.route('/patients')
def patients():
    patients = patient_queue.get_all()
    return render_template('patients.html', patients=patients)


@app.route('/add_patient', methods=['POST'])
def add_patient():
    # Get deadline hours if provided
    deadline_hours = request.form.get('deadline_hours', '')
    
    # Calculate deadline timestamp
    arrival_time = time.time()
    if deadline_hours and deadline_hours.strip():
        deadline = arrival_time + (int(deadline_hours) * 3600)  # Convert hours to seconds
    else:
        deadline = float('inf')  # No deadline set
    
    patient = {
        'id': request.form['id'],
        'name': request.form['name'],
        'age': int(request.form['age']),
        'phone': request.form['phone'],
        'city': request.form['city'],
        'blood_group': request.form['blood_group'],
        'urgency': int(request.form['urgency']),
        'deadline': deadline,
        'arrival_time': arrival_time
    }
    
    # Add to priority queue
    patient_queue.enqueue(patient)
    
    # Save to file
    with open(PATIENTS_FILE, 'a') as f:
        f.write(f"{patient['id']},{patient['name']},{patient['age']},{patient['phone']},"
                f"{patient['city']},{patient['blood_group']},{patient['urgency']},"
                f"{deadline},{arrival_time}\n")
    
    deadline_msg = ''
    if deadline != float('inf'):
        hours_left = (deadline - arrival_time) / 3600
        deadline_msg = f' (Deadline: {hours_left:.1f} hours)'
    
    return jsonify({
        'success': True,
        'message': f'Patient added to priority queue{deadline_msg}',
        'urgency_label': get_urgency_label(patient['urgency']),
        'queue_size': patient_queue.size()
    })


@app.route('/serve_patient', methods=['POST'])
def serve_patient():
    patient = patient_queue.dequeue()
    
    if patient:
        return jsonify({
            'success': True,
            'patient': patient,
            'urgency_label': get_urgency_label(patient['urgency']),
            'remaining': patient_queue.size()
        })
    else:
        return jsonify({
            'success': False,
            'message': 'No patients in queue'
        })


@app.route('/peek_patient', methods=['GET'])
def peek_patient():
    patient = patient_queue.peek()
    
    if patient:
        return jsonify({
            'success': True,
            'patient': patient,
            'urgency_label': get_urgency_label(patient['urgency'])
        })
    else:
        return jsonify({
            'success': False,
            'message': 'No patients in queue'
        })


def get_urgency_label(urgency):
    labels = {1: 'CRITICAL', 2: 'URGENT', 3: 'NORMAL'}
    return labels.get(urgency, 'UNKNOWN')


# ---------- Blood Compatibility Check ----------

@app.route('/compatibility')
def compatibility():
    donors = read_csv(DONORS_FILE)
    return render_template('compatibility.html', donors=donors)


@app.route('/check_compatibility', methods=['POST'])
def check_compatibility_route():
    donor_blood = request.form.get('donor_blood', '').strip()
    patient_blood = request.form.get('patient_blood', '').strip()
    
    if not donor_blood or not patient_blood:
        return jsonify({
            'compatible': False,
            'message': 'Please provide both blood types'
        })
    
    is_compatible = check_compatibility(donor_blood, patient_blood)
    
    if is_compatible:
        message = f"✓ COMPATIBLE: {donor_blood} donor CAN donate to {patient_blood} patient."
    else:
        message = f"✗ INCOMPATIBLE: {donor_blood} donor CANNOT donate to {patient_blood} patient."
    
    return jsonify({
        'compatible': is_compatible,
        'message': message,
        'donor_blood': donor_blood,
        'patient_blood': patient_blood
    })


@app.route('/find_compatible_donors', methods=['POST'])
def find_compatible_donors():
    patient_blood = request.form.get('patient_blood', '').strip()
    
    if not patient_blood:
        return jsonify({'donors': [], 'message': 'Please provide patient blood type'})
    
    donors = read_csv(DONORS_FILE)
    compatible_donors = [
        {
            'id': donor[0],
            'name': donor[1],
            'blood_group': donor[2],
            'age': donor[3],
            'phone': donor[4]
        }
        for donor in donors
        if check_compatibility(donor[2], patient_blood)
    ]
    
    return jsonify({
        'donors': compatible_donors,
        'count': len(compatible_donors),
        'patient_blood': patient_blood
    })


if __name__ == '__main__':
    app.run(debug=True)

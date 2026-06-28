# -*- coding: utf-8 -*-
# FLASK_APP = app.py
# KẾT HỢP FIREBASE + CSV - ĐỌC CSV KHI KHỞI TẠO, GHI APPOINTMENTS VÀO FIRESTORE

import os
import csv
import json
import datetime
import math
import pickle
import re
from flask import Flask, request, render_template_string, jsonify, session
import firebase_admin
from firebase_admin import credentials, firestore
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# ========== CẤU HÌNH ==========
app = Flask(__name__)
app.secret_key = 'SURVIVAL_FIREBASE_2026'

# Khởi tạo Firebase Admin SDK
try:
    cred = credentials.Certificate('serviceAccountKey.json')
    firebase_admin.initialize_app(cred)
    db = firestore.client()
    print("✅ Kết nối Firebase thành công")
except FileNotFoundError:
    print("❌ Không tìm thấy serviceAccountKey.json")
    db = None
except Exception as e:
    print(f"❌ Lỗi kết nối Firebase: {e}")
    db = None

# ========== CẤU HÌNH GMAIL ==========
SCOPES = ['https://www.googleapis.com/auth/gmail.send']

# ========== ĐƯỜNG DẪN FILE ==========
DATA_DIR = './data'
os.makedirs(DATA_DIR, exist_ok=True)

CLINICS_CSV = os.path.join(DATA_DIR, 'clinics.csv')
DOCTORS_CSV = os.path.join(DATA_DIR, 'doctors.csv')
APPOINTMENTS_CSV = os.path.join(DATA_DIR, 'appointments.csv')

# ========== TẠO FILE CSV MẪU NẾU CHƯA CÓ ==========
def init_sample_csv():
    # Clinics CSV - 5 phòng khám Hà Đông
    if not os.path.exists(CLINICS_CSV):
        clinics = [
            ['clinic_id','name','address','lat','lon','phone','working_hours'],
            ['C01','PKĐK Quang Trung','123 Quang Trung, Ha Dong, Ha Noi','20.9714','105.7642','0243356789','07:00-19:00'],
            ['C02','PKĐK Ha Dong','45 Nguyen Van Loc, Ha Dong, Ha Noi','20.9725','105.7635','0243388776','07:30-20:00'],
            ['C03','PK Tai Mui Hong','78 Le Loi, Ha Dong, Ha Noi','20.9698','105.7660','0243344556','08:00-17:00'],
            ['C04','PK Nhi Dong','12 Tran Phu, Ha Dong, Ha Noi','20.9732','105.7618','0243377889','07:00-18:30'],
            ['C05','PK Phu San','56 Le Trong Tan, Ha Dong, Ha Noi','20.9701','105.7675','0243399001','08:30-20:30']
        ]
        with open(CLINICS_CSV, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerows(clinics)
        print("✅ Đã tạo clinics.csv")

    # Doctors CSV - 10 bác sĩ (sửa available_hours dùng | thay vì ,)
    if not os.path.exists(DOCTORS_CSV):
        doctors = [
            ['doctor_id','name','specialty','clinic_id','available_hours','symptoms'],
            ['D01','Nguyen Van An','Noi tong quat','C01','07:00-12:00|13:00-17:00','sot|ho|dau bung|met moi'],
            ['D02','Tran Thi Bich','San phu khoa','C05','08:00-12:00|14:00-17:30','thai san|kinh nguyet|viem nhiem'],
            ['D03','Le Van Cuong','Nhi khoa','C04','07:30-11:30|13:30-16:30','tre em|sot cao|ho dai ngay'],
            ['D04','Pham Thi Dung','Da lieu','C01','08:30-12:30|13:30-17:30','phat ban|ngua|mun trung ca'],
            ['D05','Hoang Van Em','Tai Mui Hong','C03','08:00-12:00|13:00-17:00','viem hong|nghet mui|dau tai'],
            ['D06','Nguyen Thi Phuong','Noi tim mach','C02','07:30-11:30|14:00-18:00','tim dap nhanh|tuc nguc|kho tho'],
            ['D07','Trinh Van Giap','Chinh hinh','C05','09:00-12:00|14:00-18:00','dau xuong|trat khop|te bao'],
            ['D08','Bui Thi Hanh','Mat','C03','08:00-12:00|13:30-17:00','mo mat|nhin mo|dau mat'],
            ['D09','Vu Van I','Rang Ham Mat','C02','07:30-11:30|13:00-16:30','dau rang|sang lung|chay mau'],
            ['D10','Ly Thi Kieu','Dinh duong','C04','08:30-12:30|13:30-17:30','sut can|bieng an|tieu duong']
        ]
        with open(DOCTORS_CSV, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerows(doctors)
        print("✅ Đã tạo doctors.csv")

    # Appointments CSV - rỗng ban đầu
    if not os.path.exists(APPOINTMENTS_CSV):
        with open(APPOINTMENTS_CSV, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['appt_id','patient_name','patient_email','doctor_id','clinic_id','date','time_slot','symptom','status','created_at'])
        print("✅ Đã tạo appointments.csv")

init_sample_csv()

# ========== ĐỌC DỮ LIỆU VÀO BỘ NHỚ ==========
def read_csv(filename):
    data = []
    if not os.path.exists(filename):
        print(f"⚠️ File không tồn tại: {filename}")
        return data
    with open(filename, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            # Bỏ qua dòng trống
            if not any(row.values()):
                continue
            # Xử lý từng cột, thay None bằng chuỗi rỗng
            for key in row:
                if row[key] is None:
                    row[key] = ''
                else:
                    row[key] = str(row[key]).strip()
            # Chuyển đổi lat, lon sang float
            if 'lat' in row and row['lat']:
                try:
                    row['lat'] = float(row['lat'])
                except ValueError:
                    row['lat'] = 0.0
            else:
                row['lat'] = 0.0
            if 'lon' in row and row['lon']:
                try:
                    row['lon'] = float(row['lon'])
                except ValueError:
                    row['lon'] = 0.0
            else:
                row['lon'] = 0.0
            data.append(row)
    return data

clinics_data = read_csv(CLINICS_CSV)
doctors_data = read_csv(DOCTORS_CSV)
appointments_data = read_csv(APPOINTMENTS_CSV)

print(f"📂 Đọc được {len(clinics_data)} phòng khám")
print(f"📂 Đọc được {len(doctors_data)} bác sĩ")
print(f"📂 Đọc được {len(appointments_data)} lịch hẹn")

# ========== HÀM TÍNH KHOẢNG CÁCH ==========
def haversine(lat1, lon1, lat2, lon2):
    R = 6371
    dlat = math.radians(float(lat2) - float(lat1))
    dlon = math.radians(float(lon2) - float(lon1))
    a = math.sin(dlat/2)**2 + math.cos(math.radians(float(lat1))) * math.cos(math.radians(float(lat2))) * math.sin(dlon/2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
    return R * c

# ========== LOGIC NGHIỆP VỤ ==========
def find_nearest_clinic(user_lat, user_lon):
    nearest = None
    min_dist = float('inf')
    for clinic in clinics_data:
        d = haversine(user_lat, user_lon, clinic['lat'], clinic['lon'])
        if d < min_dist:
            min_dist = d
            nearest = clinic
    return nearest, min_dist

def find_doctors_by_symptom(symptom, clinic_id=None):
    matched = []
    for doctor in doctors_data:
        if not doctor.get('symptoms'):
            continue
        if symptom in doctor['symptoms'].split('|'):
            if clinic_id is None or doctor.get('clinic_id') == clinic_id:
                matched.append(doctor)
    return matched

def check_conflict(doctor_id, date, time_slot):
    for appt in appointments_data:
        if appt.get('doctor_id') == doctor_id and appt.get('date') == date and appt.get('time_slot') == time_slot:
            return True
    return False

def suggest_alternatives(doctor_id, date, available_hours):
    slots = []
    if not available_hours:
        return slots
    for part in available_hours.split('|'):
        start, end = part.strip().split('-')
        start_h = int(start.split(':')[0])
        end_h = int(end.split(':')[0])
        for h in range(start_h, end_h):
            slot = f"{h:02d}:00-{h+1:02d}:00"
            if not check_conflict(doctor_id, date, slot):
                slots.append(slot)
    return slots[:5]

# ========== GMAIL API ==========
def get_gmail_service():
    creds = None
    token_file = 'token.pickle'
    if os.path.exists(token_file):
        with open(token_file, 'rb') as token:
            creds = pickle.load(token)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file('credentials.json', SCOPES)
            creds = flow.run_local_server(port=0)
        with open(token_file, 'wb') as token:
            pickle.dump(creds, token)
    return build('gmail', 'v1', credentials=creds)

def send_email_gmail(service, to, subject, body):
    from email.mime.text import MIMEText
    import base64
    message = MIMEText(body, 'plain', 'utf-8')
    message['to'] = to
    message['subject'] = subject
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode('utf-8')
    try:
        service.users().messages().send(userId='me', body={'raw': raw}).execute()
        return True
    except HttpError as e:
        print(f"Lỗi gửi email: {e}")
        return False

# ========== SYNC APPOINTMENTS VỚI FIRESTORE ==========
def sync_appointment_to_firestore(appt_data):
    """Ghi appointment vào Firestore và CSV"""
    # Ghi vào CSV
    appointments_data.append(appt_data)
    with open(APPOINTMENTS_CSV, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, ['appt_id','patient_name','patient_email','doctor_id','clinic_id','date','time_slot','symptom','status','created_at'])
        writer.writeheader()
        writer.writerows(appointments_data)
    
    # Ghi vào Firestore
    if db:
        try:
            doc_id = appt_data['appt_id']
            db.collection('appointments').document(doc_id).set(appt_data)
            print(f"✅ Đã sync appointment {doc_id} lên Firestore")
        except Exception as e:
            print(f"⚠️ Lỗi sync Firestore: {e}")
    return True

def sync_clinics_to_firestore():
    """Đồng bộ clinics từ CSV lên Firestore"""
    if not db:
        print("⚠️ Firebase chưa kết nối, bỏ qua sync clinics")
        return
    for clinic in clinics_data:
        if not clinic.get('clinic_id'):
            print(f"⚠️ Bỏ qua clinic không có ID: {clinic}")
            continue
        try:
            db.collection('clinics').document(clinic['clinic_id']).set(clinic)
            print(f"✅ Đã sync clinic: {clinic.get('name', 'unknown')}")
        except Exception as e:
            print(f"⚠️ Lỗi sync clinic {clinic.get('clinic_id')}: {e}")

def sync_doctors_to_firestore():
    """Đồng bộ doctors từ CSV lên Firestore"""
    if not db:
        print("⚠️ Firebase chưa kết nối, bỏ qua sync doctors")
        return
    for doctor in doctors_data:
        if not doctor.get('doctor_id'):
            print(f"⚠️ Bỏ qua doctor không có ID: {doctor}")
            continue
        # Đảm bảo các trường không bị None
        for key in doctor:
            if doctor[key] is None:
                doctor[key] = ''
        try:
            db.collection('doctors').document(doctor['doctor_id']).set(doctor)
            print(f"✅ Đã sync doctor: {doctor.get('name', 'unknown')}")
        except Exception as e:
            print(f"⚠️ Lỗi sync doctor {doctor.get('doctor_id')}: {e}")

# ========== FLASK ROUTES ==========
HTML_TEMPLATE = '''
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Đặt lịch khám online - Hà Đông</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        body { background: #f0f4f8; font-family: 'Segoe UI', sans-serif; }
        .container { max-width: 1000px; margin: 20px auto; }
        .card { border-radius: 16px; box-shadow: 0 8px 30px rgba(0,0,0,0.12); border: none; padding: 25px; }
        .step-indicator { display: flex; justify-content: space-between; margin-bottom: 30px; }
        .step { flex: 1; text-align: center; padding: 10px; border-bottom: 3px solid #ddd; color: #777; cursor: pointer; }
        .step.active { border-bottom-color: #0d6efd; color: #0d6efd; font-weight: bold; }
        .step.done { border-bottom-color: #198754; color: #198754; }
        #map { height: 350px; border-radius: 12px; margin: 15px 0; }
        .suggest-box { background: #fff3cd; padding: 12px; border-radius: 8px; margin-top: 10px; }
        .btn-primary { background: #0d6efd; border: none; padding: 10px 30px; border-radius: 30px; }
        .btn-success { background: #198754; border: none; padding: 10px 30px; border-radius: 30px; }
        .btn-secondary { background: #6c757d; border: none; padding: 10px 30px; border-radius: 30px; }
        .form-control, .form-select { border-radius: 10px; }
        .result-card { background: #e8f5e9; padding: 20px; border-radius: 12px; margin-top: 20px; }
        .error-card { background: #fce4ec; padding: 20px; border-radius: 12px; margin-top: 20px; }
        .clinic-marker { background: #0d6efd; color: white; padding: 5px 10px; border-radius: 20px; font-size: 12px; }
        .loading { display: none; text-align: center; padding: 20px; }
        .loading.show { display: block; }
    </style>
</head>
<body>
<div class="container">
    <div class="card">
        <h1 class="text-center mb-2">🏥 Đặt lịch khám sức khỏe trực tuyến</h1>
        <p class="text-center text-muted">Hệ thống phòng khám khu vực Hà Đông, Hà Nội</p>

        <div class="step-indicator">
            <div class="step active" onclick="goStep(1)" id="step1">📍 Vị trí</div>
            <div class="step" onclick="goStep(2)" id="step2">🩺 Triệu chứng</div>
            <div class="step" onclick="goStep(3)" id="step3">📅 Đặt lịch</div>
            <div class="step" onclick="goStep(4)" id="step4">✅ Xác nhận</div>
        </div>

        <div id="loading" class="loading">
            <div class="spinner-border text-primary" role="status">
                <span class="visually-hidden">Đang tải...</span>
            </div>
            <p>Đang xử lý...</p>
        </div>

        <div id="step1Content">
            <h5>📍 Chọn vị trí của bạn trên bản đồ</h5>
            <p class="text-muted small">Kéo thả marker đến vị trí nhà của bạn</p>
            <div id="map"></div>
            <div class="row g-2">
                <div class="col-md-6">
                    <label>Vĩ độ (Latitude)</label>
                    <input class="form-control" id="latInput" value="20.9714">
                </div>
                <div class="col-md-6">
                    <label>Kinh độ (Longitude)</label>
                    <input class="form-control" id="lngInput" value="105.7642">
                </div>
            </div>
            <button class="btn btn-primary mt-3" onclick="findNearest()">🔍 Tìm phòng khám gần nhất</button>
            <div id="nearestResult" class="mt-2"></div>
            <button class="btn btn-success mt-2" onclick="goStep(2)">Tiếp theo →</button>
        </div>

        <div id="step2Content" style="display:none;">
            <h5>🩺 Chọn triệu chứng và bác sĩ</h5>
            <div class="row">
                <div class="col-md-6">
                    <label>Triệu chứng của bạn</label>
                    <select class="form-select" id="symptomSelect" onchange="filterDoctors()">
                        <option value="sot">Sốt</option>
                        <option value="ho">Ho</option>
                        <option value="dau bung">Đau bụng</option>
                        <option value="thai san">Thai sản</option>
                        <option value="tre em">Trẻ em</option>
                        <option value="phat ban">Phát ban</option>
                        <option value="nghet mui">Nghẹt mũi</option>
                        <option value="tim dap nhanh">Tim đập nhanh</option>
                        <option value="dau xuong">Đau xương</option>
                        <option value="mo mat">Mờ mắt</option>
                        <option value="dau rang">Đau răng</option>
                        <option value="sut can">Sụt cân</option>
                    </select>
                </div>
                <div class="col-md-6">
                    <label>Chọn bác sĩ phù hợp</label>
                    <select class="form-select" id="doctorSelect" onchange="updateDoctorInfo()"></select>
                </div>
            </div>
            <div id="doctorInfo" class="mt-2"></div>
            <button class="btn btn-secondary mt-3" onclick="goStep(1)">← Quay lại</button>
            <button class="btn btn-success mt-3" onclick="goStep(3)">Tiếp theo →</button>
        </div>

        <div id="step3Content" style="display:none;">
            <h5>📅 Chọn ngày và giờ khám</h5>
            <div class="row">
                <div class="col-md-6">
                    <label>Ngày khám</label>
                    <input class="form-control" type="date" id="dateInput" onchange="checkConflict()">
                </div>
                <div class="col-md-6">
                    <label>Giờ mong muốn</label>
                    <select class="form-select" id="timeSlotSelect" onchange="checkConflict()">
                        <option value="07:00-08:00">07:00 - 08:00</option>
                        <option value="08:00-09:00">08:00 - 09:00</option>
                        <option value="09:00-10:00" selected>09:00 - 10:00</option>
                        <option value="10:00-11:00">10:00 - 11:00</option>
                        <option value="11:00-12:00">11:00 - 12:00</option>
                        <option value="13:00-14:00">13:00 - 14:00</option>
                        <option value="14:00-15:00">14:00 - 15:00</option>
                        <option value="15:00-16:00">15:00 - 16:00</option>
                        <option value="16:00-17:00">16:00 - 17:00</option>
                        <option value="17:00-18:00">17:00 - 18:00</option>
                    </select>
                </div>
            </div>
            <div id="conflictCheckResult" class="mt-2"></div>
            <button class="btn btn-secondary mt-3" onclick="goStep(2)">← Quay lại</button>
            <button class="btn btn-success mt-3" onclick="goStep(4)">Tiếp theo →</button>
        </div>

        <div id="step4Content" style="display:none;">
            <h5>✅ Xác nhận thông tin đặt lịch</h5>
            <div class="row">
                <div class="col-md-6">
                    <label>Họ tên</label>
                    <input class="form-control" id="patientName" placeholder="Nhập họ tên">
                </div>
                <div class="col-md-6">
                    <label>Email (nhận nhắc lịch)</label>
                    <input class="form-control" id="patientEmail" placeholder="example@gmail.com" type="email">
                </div>
            </div>
            <div id="summaryInfo" class="alert alert-info mt-3"></div>
            <button class="btn btn-secondary mt-2" onclick="goStep(3)">← Quay lại</button>
            <button class="btn btn-primary mt-2" onclick="confirmBooking()">📩 Xác nhận đặt lịch</button>
            <div id="bookingResult" class="mt-3"></div>
        </div>
    </div>
</div>

<script>
    let selectedClinic = null;
    let selectedDoctor = null;
    let currentStep = 1;
    let doctorsList = [];

    document.addEventListener('DOMContentLoaded', function() {
        const dateInput = document.getElementById('dateInput');
        const today = new Date();
        const futureDate = new Date(today);
        futureDate.setDate(today.getDate() + 7);
        dateInput.value = futureDate.toISOString().split('T')[0];
    });

    function goStep(n) {
        currentStep = n;
        document.querySelectorAll('.step').forEach(el => el.classList.remove('active', 'done'));
        for(let i=1; i<=4; i++) {
            document.getElementById('step'+i+'Content').style.display = (i===n) ? 'block' : 'none';
            if(i<n) document.getElementById('step'+i).classList.add('done');
            else if(i===n) document.getElementById('step'+i).classList.add('active');
        }
        if(n===2) filterDoctors();
        if(n===3) checkConflict();
        if(n===4) updateSummary();
    }

    let map, marker;

    function initMap() {
        const haDong = { lat: 20.9714, lng: 105.7642 };
        map = new google.maps.Map(document.getElementById('map'), {
            zoom: 14,
            center: haDong
        });

        marker = new google.maps.Marker({
            position: haDong,
            map: map,
            draggable: true,
            title: 'Vị trí của bạn'
        });

        google.maps.event.addListener(marker, 'dragend', function() {
            document.getElementById('latInput').value = marker.getPosition().lat();
            document.getElementById('lngInput').value = marker.getPosition().lng();
        });

        fetch('/api/clinics')
            .then(res => res.json())
            .then(data => {
                data.forEach(c => {
                    new google.maps.Marker({
                        position: { lat: c.lat, lng: c.lon },
                        map: map,
                        title: c.name,
                        icon: 'http://maps.google.com/mapfiles/ms/icons/blue-dot.png'
                    });
                });
            });
    }

    function showLoading(show) {
        document.getElementById('loading').classList.toggle('show', show);
    }

    function findNearest() {
        const lat = parseFloat(document.getElementById('latInput').value);
        const lng = parseFloat(document.getElementById('lngInput').value);
        if(isNaN(lat) || isNaN(lng)) {
            alert('Vui lòng nhập tọa độ hợp lệ');
            return;
        }
        showLoading(true);
        fetch('/api/nearest', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ lat: lat, lon: lng })
        })
        .then(res => res.json())
        .then(data => {
            showLoading(false);
            selectedClinic = data.clinic;
            document.getElementById('nearestResult').innerHTML = `
                <div class="alert alert-success">
                    ✅ Phòng khám gần nhất: <strong>${data.clinic.name}</strong><br>
                    📍 ${data.clinic.address}<br>
                    📏 Khoảng cách: ${data.distance.toFixed(2)} km
                </div>
            `;
        })
        .catch(err => {
            showLoading(false);
            document.getElementById('nearestResult').innerHTML = `<div class="alert alert-danger">❌ Lỗi: ${err.message}</div>`;
        });
    }

    function filterDoctors() {
        const symptom = document.getElementById('symptomSelect').value;
        const clinicId = selectedClinic ? selectedClinic.clinic_id : '';
        showLoading(true);
        fetch(`/api/doctors?symptom=${symptom}&clinic_id=${clinicId}`)
            .then(res => res.json())
            .then(data => {
                showLoading(false);
                doctorsList = data;
                const sel = document.getElementById('doctorSelect');
                sel.innerHTML = '';
                if(data.length === 0) {
                    sel.innerHTML = '<option value="">Không có bác sĩ phù hợp</option>';
                    return;
                }
                data.forEach(d => {
                    const opt = document.createElement('option');
                    opt.value = d.doctor_id;
                    opt.text = `${d.name} - ${d.specialty}`;
                    sel.appendChild(opt);
                });
                selectedDoctor = data[0];
                updateDoctorInfo();
            })
            .catch(err => {
                showLoading(false);
                document.getElementById('doctorInfo').innerHTML = `<div class="alert alert-danger">❌ Lỗi: ${err.message}</div>`;
            });
    }

    function updateDoctorInfo() {
        const sel = document.getElementById('doctorSelect');
        const doctorId = sel.value;
        const doctor = doctorsList.find(d => d.doctor_id === doctorId);
        if(!doctor) return;
        selectedDoctor = doctor;
        document.getElementById('doctorInfo').innerHTML = `
            <div class="alert alert-info">
                <strong>👨‍⚕️ ${doctor.name}</strong><br>
                Chuyên khoa: ${doctor.specialty}<br>
                Giờ làm việc: ${doctor.available_hours}
            </div>
        `;
    }

    function checkConflict() {
        const doctorId = document.getElementById('doctorSelect').value;
        if(!doctorId) return;
        const date = document.getElementById('dateInput').value;
        const timeSlot = document.getElementById('timeSlotSelect').value;
        if(!date) return;
        showLoading(true);
        fetch('/api/check', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ doctor_id: doctorId, date, time_slot: timeSlot })
        })
        .then(res => res.json())
        .then(data => {
            showLoading(false);
            const div = document.getElementById('conflictCheckResult');
            if(data.conflict) {
                div.innerHTML = `
                    <div class="suggest-box">
                        ⚠️ <strong>Lịch bị trùng!</strong><br>
                        Gợi ý giờ thay thế:
                        ${data.suggestions.map(s => `<span class="badge bg-warning me-1" style="cursor:pointer;" onclick="document.getElementById('timeSlotSelect').value='${s}';checkConflict();">${s}</span>`).join(' ')}
                    </div>
                `;
            } else {
                div.innerHTML = `<div class="alert alert-success">✅ Giờ khám trống</div>`;
            }
        })
        .catch(err => {
            showLoading(false);
            document.getElementById('conflictCheckResult').innerHTML = `<div class="alert alert-danger">❌ Lỗi: ${err.message}</div>`;
        });
    }

    function updateSummary() {
        const doc = document.getElementById('doctorSelect');
        const doctorName = doc.options[doc.selectedIndex]?.text || 'Chưa chọn';
        const clinicName = selectedClinic ? selectedClinic.name : 'Chưa chọn';
        document.getElementById('summaryInfo').innerHTML = `
            <strong>🏥 Phòng khám:</strong> ${clinicName}<br>
            <strong>👨‍⚕️ Bác sĩ:</strong> ${doctorName}<br>
            <strong>📅 Ngày:</strong> ${document.getElementById('dateInput').value}<br>
            <strong>🕐 Giờ:</strong> ${document.getElementById('timeSlotSelect').value}
        `;
    }

    function confirmBooking() {
        const patientName = document.getElementById('patientName').value.trim();
        const patientEmail = document.getElementById('patientEmail').value.trim();
        if(!patientName) {
            document.getElementById('bookingResult').innerHTML = `<div class="alert alert-danger">Vui lòng nhập họ tên</div>`;
            return;
        }
        if(!patientEmail || !patientEmail.includes('@')) {
            document.getElementById('bookingResult').innerHTML = `<div class="alert alert-danger">Vui lòng nhập email hợp lệ</div>`;
            return;
        }
        const data = {
            patient_name: patientName,
            patient_email: patientEmail,
            doctor_id: document.getElementById('doctorSelect').value,
            date: document.getElementById('dateInput').value,
            time_slot: document.getElementById('timeSlotSelect').value,
            symptom: document.getElementById('symptomSelect').value
        };
        document.getElementById('bookingResult').innerHTML = `<div class="alert alert-info">⏳ Đang xử lý...</div>`;
        showLoading(true);
        fetch('/api/book', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        })
        .then(res => res.json())
        .then(data => {
            showLoading(false);
            if(data.success) {
                document.getElementById('bookingResult').innerHTML = `
                    <div class="result-card">
                        ✅ <strong>Đặt lịch thành công!</strong><br>
                        Mã lịch hẹn: <strong>${data.appointment_id}</strong><br>
                        Email: ${data.email_status}
                    </div>
                `;
                document.getElementById('patientName').value = '';
                document.getElementById('patientEmail').value = '';
            } else {
                document.getElementById('bookingResult').innerHTML = `<div class="error-card">❌ Lỗi: ${data.error}</div>`;
            }
        })
        .catch(err => {
            showLoading(false);
            document.getElementById('bookingResult').innerHTML = `<div class="error-card">❌ Lỗi: ${err.message}</div>`;
        });
    }
</script>
<script src="https://maps.googleapis.com/maps/api/js?key=YOUR_GOOGLE_MAPS_API_KEY&callback=initMap" async defer></script>
</body>
</html>
'''

@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)

@app.route('/api/clinics')
def api_clinics():
    return jsonify(clinics_data)

@app.route('/api/nearest', methods=['POST'])
def api_nearest():
    data = request.json
    user_lat = data.get('lat')
    user_lon = data.get('lon')
    nearest, dist = find_nearest_clinic(user_lat, user_lon)
    return jsonify({'clinic': nearest, 'distance': dist})

@app.route('/api/doctors')
def api_doctors():
    symptom = request.args.get('symptom', 'sot')
    clinic_id = request.args.get('clinic_id')
    doctors = find_doctors_by_symptom(symptom, clinic_id)
    return jsonify(doctors)

@app.route('/api/check', methods=['POST'])
def api_check():
    data = request.json
    doctor_id = data.get('doctor_id')
    date = data.get('date')
    time_slot = data.get('time_slot')
    conflict = check_conflict(doctor_id, date, time_slot)
    suggestions = []
    if conflict:
        doctor = next((d for d in doctors_data if d.get('doctor_id') == doctor_id), None)
        if doctor:
            suggestions = suggest_alternatives(doctor_id, date, doctor.get('available_hours', ''))
    return jsonify({'conflict': conflict, 'suggestions': suggestions})

@app.route('/api/book', methods=['POST'])
def api_book():
    data = request.json
    patient_name = data.get('patient_name')
    patient_email = data.get('patient_email')
    doctor_id = data.get('doctor_id')
    date = data.get('date')
    time_slot = data.get('time_slot')
    symptom = data.get('symptom')

    if check_conflict(doctor_id, date, time_slot):
        return jsonify({'success': False, 'error': 'Lịch đã bị trùng'})

    doctor = next((d for d in doctors_data if d.get('doctor_id') == doctor_id), None)
    if not doctor:
        return jsonify({'success': False, 'error': 'Không tìm thấy bác sĩ'})
    clinic_id = doctor.get('clinic_id', '')

    appt_id = f"APT{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}"
    appt_data = {
        'appt_id': appt_id,
        'patient_name': patient_name,
        'patient_email': patient_email,
        'doctor_id': doctor_id,
        'clinic_id': clinic_id,
        'date': date,
        'time_slot': time_slot,
        'symptom': symptom,
        'status': 'confirmed',
        'created_at': datetime.datetime.now().isoformat()
    }

    sync_appointment_to_firestore(appt_data)

    email_status = "Chưa gửi"
    try:
        service = get_gmail_service()
        clinic = next((c for c in clinics_data if c.get('clinic_id') == clinic_id), None)
        clinic_name = clinic.get('name', 'Phòng khám') if clinic else 'Phòng khám'
        subject = f"Nhắc lịch khám - {date} {time_slot}"
        body = f"Xin chào {patient_name},\n\nBạn đã đặt lịch khám tại {clinic_name} với bác sĩ {doctor.get('name', 'Bác sĩ')} vào lúc {time_slot} ngày {date}.\nTriệu chứng: {symptom}.\n\nVui lòng đến đúng giờ."
        send_email_gmail(service, patient_email, subject, body)
        email_status = "Đã gửi thành công"
    except Exception as e:
        email_status = f"Lỗi Gmail: {str(e)}"

    return jsonify({
        'success': True,
        'appointment_id': appt_id,
        'patient_email': patient_email,
        'email_status': email_status
    })

# ========== KHỞI ĐỘNG ==========
if __name__ == '__main__':
    print("=" * 50)
    print("🚀 KHỞI ĐỘNG MEDICAL BOOKING SYSTEM")
    print("=" * 50)
    
    # Sync dữ liệu CSV lên Firestore khi khởi động
    if db:
        try:
            print("📤 Đồng bộ dữ liệu lên Firestore...")
            sync_clinics_to_firestore()
            sync_doctors_to_firestore()
            print("✅ Đã đồng bộ dữ liệu từ CSV lên Firestore")
        except Exception as e:
            print(f"⚠️ Lỗi đồng bộ Firestore: {e}")
    else:
        print("⚠️ Firebase chưa kết nối, bỏ qua đồng bộ")
    
    print("=" * 50)
    print("🌐 Mở trình duyệt: http://localhost:5000")
    print("=" * 50)
    
    app.run(debug=True, host='0.0.0.0', port=5000)
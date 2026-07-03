# -*- coding: utf-8 -*-
# FLASK_APP = app.py
# MEDICAL BOOKING SYSTEM - FIREBASE + SMTP + OPENSTREETMAP
# SỬ DỤNG FILE CSV CÓ SẴN: clinics.csv, doctor.csv, appointments.csv
# THÊM NGÀY SINH VÀ SỐ ĐIỆN THOẠI
# GỬI EMAIL HTML ĐẸP MẮT

import os
import csv
import datetime
import math
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import Flask, request, render_template_string, jsonify
import firebase_admin
from firebase_admin import credentials, firestore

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

# ========== CẤU HÌNH EMAIL SMTP ==========
EMAIL_SENDER = "pkdkhadong2026@gmail.com"
EMAIL_PASSWORD = "bnuh bppb szhn sjpr"
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 465

# ========== ĐƯỜNG DẪN FILE ==========
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
os.makedirs(DATA_DIR, exist_ok=True)

CLINICS_CSV = os.path.join(DATA_DIR, 'clinics.csv')
DOCTOR_CSV = os.path.join(DATA_DIR, 'doctor.csv')
APPOINTMENTS_CSV = os.path.join(DATA_DIR, 'appointments.csv')

# ========== ĐỌC DỮ LIỆU CSV ==========
def read_csv(filename):
    data = []
    if not os.path.exists(filename):
        print(f"❌ File không tồn tại: {filename}")
        return data
    with open(filename, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            if not any(row.values()):
                continue
            for key in row:
                if row[key] is None:
                    row[key] = ''
                else:
                    row[key] = str(row[key]).strip()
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
doctors_data = read_csv(DOCTOR_CSV)
appointments_data = read_csv(APPOINTMENTS_CSV)

print(f"📂 Đọc được {len(clinics_data)} phòng khám")
print(f"📂 Đọc được {len(doctors_data)} bác sĩ")
print(f"📂 Đọc được {len(appointments_data)} lịch hẹn")

# ========== TẠO DỮ LIỆU MẪU TẠM NẾU KHÔNG CÓ FILE ==========
if not clinics_data:
    clinics_data = [
        {'clinic_id': 'C01', 'name': 'Phòng Khám Đa Khoa Quang Trung', 'address': '123 Quang Trung, Hà Đông', 'lat': 20.9714, 'lon': 105.7642, 'phone': '0243356789', 'working_hours': '07:00-19:00'}
    ]
    print("⚠️ Tạo dữ liệu mẫu clinics_data tạm thời.")

if not doctors_data:
    doctors_data = [
        {'doctor_id': 'D01', 'name': 'Nguyễn Văn An', 'specialty': 'Nội tổng quát', 'clinic_id': 'C01', 'available_hours': '07:00-12:00|13:00-17:00', 'symptoms': 'sốt|ho|đau bụng'}
    ]
    print("⚠️ Tạo dữ liệu mẫu doctors_data tạm thời.")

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

# ========== GỬI EMAIL HTML ==========
def build_appointment_email(patient_name, patient_email, patient_phone, patient_dob,
                            doctor_name, clinic_name, date, time_slot, symptom):
    """Tạo nội dung email HTML đẹp mắt"""
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Xác nhận đặt lịch khám</title>
        <style>
            body {{
                font-family: Arial, sans-serif;
                background-color: #f4f7fc;
                margin: 0;
                padding: 20px;
            }}
            .container {{
                max-width: 600px;
                margin: 0 auto;
                background: #ffffff;
                border-radius: 12px;
                box-shadow: 0 4px 12px rgba(0,0,0,0.1);
                overflow: hidden;
            }}
            .header {{
                background: linear-gradient(135deg, #0d6efd, #0a58ca);
                color: white;
                padding: 30px 20px;
                text-align: center;
            }}
            .header h1 {{
                margin: 0;
                font-size: 24px;
                font-weight: 600;
            }}
            .header p {{
                margin: 5px 0 0;
                opacity: 0.9;
            }}
            .content {{
                padding: 30px 25px;
            }}
            .content h2 {{
                color: #0d6efd;
                font-size: 20px;
                margin-top: 0;
                border-bottom: 2px solid #e9ecef;
                padding-bottom: 10px;
            }}
            .info-grid {{
                display: grid;
                grid-template-columns: 1fr 2fr;
                gap: 10px 20px;
                margin: 20px 0;
            }}
            .info-grid .label {{
                font-weight: 600;
                color: #495057;
            }}
            .info-grid .value {{
                color: #212529;
            }}
            .highlight {{
                background: #e8f5e9;
                border-left: 4px solid #198754;
                padding: 12px 15px;
                border-radius: 6px;
                margin: 20px 0;
            }}
            .footer {{
                background: #f8f9fa;
                padding: 15px 25px;
                text-align: center;
                color: #6c757d;
                font-size: 13px;
                border-top: 1px solid #e9ecef;
            }}
            .footer a {{
                color: #0d6efd;
                text-decoration: none;
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>🏥 XÁC NHẬN ĐẶT LỊCH KHÁM</h1>
                <p>Cảm ơn bạn đã tin tưởng sử dụng dịch vụ của chúng tôi</p>
            </div>
            <div class="content">
                <h2>📋 Thông tin lịch hẹn</h2>
                <div class="info-grid">
                    <span class="label">Họ tên:</span>
                    <span class="value">{patient_name}</span>
                    <span class="label">Email:</span>
                    <span class="value">{patient_email}</span>
                    <span class="label">Số điện thoại:</span>
                    <span class="value">{patient_phone}</span>
                    <span class="label">Ngày sinh:</span>
                    <span class="value">{patient_dob if patient_dob else 'Chưa cập nhật'}</span>
                    <span class="label">Phòng khám:</span>
                    <span class="value"><strong>{clinic_name}</strong></span>
                    <span class="label">Bác sĩ:</span>
                    <span class="value">{doctor_name}</span>
                    <span class="label">Ngày khám:</span>
                    <span class="value">{date}</span>
                    <span class="label">Giờ khám:</span>
                    <span class="value">{time_slot}</span>
                    <span class="label">Triệu chứng:</span>
                    <span class="value">{symptom}</span>
                </div>
                <div class="highlight">
                    <strong>📌 Lưu ý:</strong> Vui lòng đến đúng giờ và mang theo giấy tờ tùy thân.
                    Nếu cần thay đổi, vui lòng liên hệ phòng khám ít nhất 24 giờ trước.
                </div>
            </div>
            <div class="footer">
                <p>© 2026 Hệ thống đặt lịch khám sức khỏe trực tuyến</p>
                <p>Mọi thắc mắc xin liên hệ: <a href="mailto:{EMAIL_SENDER}">{EMAIL_SENDER}</a></p>
                <p>Email này được gửi tự động, vui lòng không trả lời.</p>
            </div>
        </div>
    </body>
    </html>
    """

def send_email_smtp(to, subject, html_body):
    """Gửi email với nội dung HTML đẹp mắt"""
    try:
        msg = MIMEMultipart('alternative')
        msg['From'] = EMAIL_SENDER
        msg['To'] = to
        msg['Subject'] = subject

        # Plain text dự phòng
        plain_text = "Xem email này với trình duyệt hỗ trợ HTML."
        part_plain = MIMEText(plain_text, 'plain', 'utf-8')
        msg.attach(part_plain)

        # HTML
        part_html = MIMEText(html_body, 'html', 'utf-8')
        msg.attach(part_html)

        with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT) as server:
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.sendmail(EMAIL_SENDER, to, msg.as_string())

        print(f"✅ Đã gửi email HTML đến: {to}")
        return True
    except Exception as e:
        print(f"❌ Lỗi gửi email: {e}")
        return False

# ========== SYNC LÊN FIRESTORE ==========
def sync_clinics_to_firestore():
    if not db:
        return
    for clinic in clinics_data:
        clinic_id = clinic.get('clinic_id', '').strip()
        name = clinic.get('name', '').strip()
        if not clinic_id or not name:
            continue
        for key in clinic:
            if clinic[key] is None:
                clinic[key] = ''
        try:
            db.collection('clinics').document(clinic_id).set(clinic)
            print(f"✅ Đã sync clinic: {name}")
        except Exception as e:
            print(f"⚠️ Lỗi sync clinic {clinic_id}: {e}")

def sync_doctors_to_firestore():
    if not db:
        return
    for doctor in doctors_data:
        if not doctor.get('doctor_id'):
            continue
        for key in doctor:
            if doctor[key] is None:
                doctor[key] = ''
        try:
            db.collection('doctors').document(doctor['doctor_id']).set(doctor)
            print(f"✅ Đã sync doctor: {doctor.get('name', 'unknown')}")
        except Exception as e:
            print(f"⚠️ Lỗi sync doctor: {e}")

def sync_appointment_to_firestore(appt_data):
    appointment_fields = [
        'appt_id','patient_name','patient_email','patient_dob','patient_phone',
        'doctor_id','clinic_id','date','time_slot','symptom','status','created_at'
    ]
    clean_appt = {}
    for field in appointment_fields:
        clean_appt[field] = appt_data.get(field, '')
    existing_data = []
    if os.path.exists(APPOINTMENTS_CSV):
        with open(APPOINTMENTS_CSV, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                existing_data.append(row)
    existing_data.append(clean_appt)
    with open(APPOINTMENTS_CSV, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=appointment_fields)
        writer.writeheader()
        writer.writerows(existing_data)
    appointments_data.clear()
    appointments_data.extend(existing_data)
    if db:
        try:
            doc_id = appt_data['appt_id']
            db.collection('appointments').document(doc_id).set(appt_data)
            print(f"✅ Đã sync appointment {doc_id} lên Firestore")
        except Exception as e:
            print(f"⚠️ Lỗi sync Firestore: {e}")
    return True

# ========== HTML TEMPLATE ==========
HTML_TEMPLATE = '''
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Đặt lịch khám online - Hà Đông</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <style>
        body { background: #f0f4f8; font-family: 'Segoe UI', sans-serif; }
        .container { max-width: 1000px; margin: 20px auto; }
        .card { border-radius: 16px; box-shadow: 0 8px 30px rgba(0,0,0,0.12); border: none; padding: 25px; }
        .step-indicator { display: flex; justify-content: space-between; margin-bottom: 30px; }
        .step { flex: 1; text-align: center; padding: 10px; border-bottom: 3px solid #ddd; color: #777; cursor: pointer; }
        .step.active { border-bottom-color: #0d6efd; color: #0d6efd; font-weight: bold; }
        .step.done { border-bottom-color: #198754; color: #198754; }
        #map { height: 400px; border-radius: 12px; margin: 15px 0; border: 2px solid #ddd; }
        .suggest-box { background: #fff3cd; padding: 12px; border-radius: 8px; margin-top: 10px; }
        .btn-primary { background: #0d6efd; border: none; padding: 10px 30px; border-radius: 30px; }
        .btn-success { background: #198754; border: none; padding: 10px 30px; border-radius: 30px; }
        .btn-secondary { background: #6c757d; border: none; padding: 10px 30px; border-radius: 30px; }
        .form-control, .form-select { border-radius: 10px; }
        .result-card { background: #e8f5e9; padding: 20px; border-radius: 12px; margin-top: 20px; }
        .error-card { background: #fce4ec; padding: 20px; border-radius: 12px; margin-top: 20px; }
        .loading { display: none; text-align: center; padding: 20px; }
        .loading.show { display: block; }
        .leaflet-marker-icon { cursor: grab !important; }
        .leaflet-marker-icon:active { cursor: grabbing !important; }
        .map-info { font-size: 14px; color: #666; margin-top: 5px; }
        .clinic-badge { background: #0d6efd; color: white; padding: 2px 10px; border-radius: 12px; font-size: 12px; display: inline-block; }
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
            <h5>📍 Kéo thả marker đến vị trí nhà của bạn</h5>
            <p class="text-muted small">💡 Click trên bản đồ cũng có thể đặt vị trí</p>
            <div id="map"></div>
            <div class="row g-2">
                <div class="col-md-6">
                    <label>Vĩ độ (Latitude)</label>
                    <input class="form-control" id="latInput" value="20.9714" readonly>
                </div>
                <div class="col-md-6">
                    <label>Kinh độ (Longitude)</label>
                    <input class="form-control" id="lngInput" value="105.7642" readonly>
                </div>
            </div>
            <div class="text-center mt-2">
                <button class="btn btn-primary" onclick="findNearest()">🔍 Tìm phòng khám gần nhất</button>
            </div>
            <div id="nearestResult" class="mt-2"></div>
            <button class="btn btn-success mt-2" onclick="goStep(2)">Tiếp theo →</button>
        </div>

        <div id="step2Content" style="display:none;">
            <h5>🩺 Chọn triệu chứng và bác sĩ</h5>
            <div class="row">
                <div class="col-md-6">
                    <label>Triệu chứng của bạn</label>
                    <select class="form-select" id="symptomSelect" onchange="filterDoctors()">
                        <option value="sốt">Sốt</option>
                        <option value="ho">Ho</option>
                        <option value="đau bụng">Đau bụng</option>
                        <option value="thai sản">Thai sản</option>
                        <option value="trẻ em">Trẻ em</option>
                        <option value="phát ban">Phát ban</option>
                        <option value="nghẹt mũi">Nghẹt mũi</option>
                        <option value="tim đập nhanh">Tim đập nhanh</option>
                        <option value="đau xương">Đau xương</option>
                        <option value="mờ mắt">Mờ mắt</option>
                        <option value="đau răng">Đau răng</option>
                        <option value="sụt cân">Sụt cân</option>
                        <option value="mệt mỏi">Mệt mỏi</option>
                        <option value="chóng mặt">Chóng mặt</option>
                        <option value="tiêu chảy">Tiêu chảy</option>
                        <option value="huyết áp cao">Huyết áp cao</option>
                        <option value="tức ngực">Tức ngực</option>
                        <option value="khó thở">Khó thở</option>
                        <option value="đau lưng">Đau lưng</option>
                        <option value="đau khớp">Đau khớp</option>
                        <option value="răng hàm mặt">Răng hàm mặt</option>
                    </select>
                </div>
                <div class="col-md-6">
                    <label>Chọn bác sĩ phù hợp</label>
                    <select class="form-select" id="doctorSelect" onchange="updateDoctorInfo()"></select>
                </div>
            </div>
            <div id="doctorInfo" class="mt-2"></div>
            <div id="clinicNote" class="mt-2 text-muted small"></div>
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
            <div class="row mt-2">
                <div class="col-md-6">
                    <label>Ngày sinh</label>
                    <input class="form-control" id="patientDob" type="date">
                </div>
                <div class="col-md-6">
                    <label>Số điện thoại</label>
                    <input class="form-control" id="patientPhone" placeholder="0987654321" type="tel">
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
    let map, marker;

    document.addEventListener('DOMContentLoaded', function() {
        const dateInput = document.getElementById('dateInput');
        const today = new Date();
        const futureDate = new Date(today);
        futureDate.setDate(today.getDate() + 7);
        dateInput.value = futureDate.toISOString().split('T')[0];
        initMap();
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

    function initMap() {
        const haDong = [20.9714, 105.7642];
        map = L.map('map', {
            center: haDong,
            zoom: 14,
            zoomControl: true
        });
        
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            maxZoom: 19,
            attribution: '© OpenStreetMap'
        }).addTo(map);
        
        marker = L.marker(haDong, {
            draggable: true,
            autoPan: true,
            title: 'Kéo tôi đến vị trí nhà bạn'
        }).addTo(map);
        
        marker.on('dragend', function(e) {
            const pos = e.target.getLatLng();
            document.getElementById('latInput').value = pos.lat.toFixed(6);
            document.getElementById('lngInput').value = pos.lng.toFixed(6);
        });
        
        map.on('click', function(e) {
            const pos = e.latlng;
            marker.setLatLng(pos);
            document.getElementById('latInput').value = pos.lat.toFixed(6);
            document.getElementById('lngInput').value = pos.lng.toFixed(6);
        });
        
        fetch('/api/clinics')
            .then(res => res.json())
            .then(data => {
                data.forEach(c => {
                    L.marker([c.lat, c.lon])
                        .addTo(map)
                        .bindPopup(`<strong>${c.name}</strong><br>${c.address}<br>📞 ${c.phone}`);
                });
            })
            .catch(err => console.error('Lỗi tải phòng khám:', err));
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
                    document.getElementById('doctorInfo').innerHTML = '<div class="alert alert-warning">Không tìm thấy bác sĩ cho triệu chứng này</div>';
                    document.getElementById('clinicNote').innerHTML = '';
                    return;
                }
                const nearClinicId = selectedClinic ? selectedClinic.clinic_id : '';
                const hasNear = data.some(d => d.clinic_id === nearClinicId);
                if (nearClinicId && !hasNear) {
                    document.getElementById('clinicNote').innerHTML = `
                        <span class="text-warning">⚠️ Phòng khám gần nhất không có bác sĩ cho triệu chứng này. Hiển thị bác sĩ từ các phòng khám khác.</span>
                    `;
                } else {
                    document.getElementById('clinicNote').innerHTML = '';
                }
                data.forEach(d => {
                    const opt = document.createElement('option');
                    opt.value = d.doctor_id;
                    const clinicName = getClinicName(d.clinic_id);
                    opt.text = `${d.name} - ${d.specialty} (${clinicName})`;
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

    function getClinicName(clinicId) {
        const clinicMap = {
            'C01': 'Quang Trung',
            'C02': 'Hà Đông',
            'C03': 'Tai Mũi Họng',
            'C04': 'Nhi Đồng',
            'C05': 'Phụ Sản',
            'C06': 'Xa La',
            'C07': 'Yên Nghĩa',
            'C08': 'Vân Quan'
        };
        return clinicMap[clinicId] || clinicId;
    }

    function updateDoctorInfo() {
        const sel = document.getElementById('doctorSelect');
        const doctorId = sel.value;
        const doctor = doctorsList.find(d => d.doctor_id === doctorId);
        if(!doctor) return;
        selectedDoctor = doctor;
        const clinicName = getClinicName(doctor.clinic_id);
        document.getElementById('doctorInfo').innerHTML = `
            <div class="alert alert-info">
                <strong>👨‍⚕️ ${doctor.name}</strong><br>
                Chuyên khoa: ${doctor.specialty}<br>
                Phòng khám: ${clinicName}<br>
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
        const patientDob = document.getElementById('patientDob').value;
        const patientPhone = document.getElementById('patientPhone').value.trim();

        if(!patientName) {
            document.getElementById('bookingResult').innerHTML = `<div class="alert alert-danger">Vui lòng nhập họ tên</div>`;
            return;
        }
        if(!patientEmail || !patientEmail.includes('@')) {
            document.getElementById('bookingResult').innerHTML = `<div class="alert alert-danger">Vui lòng nhập email hợp lệ</div>`;
            return;
        }
        if(!patientPhone || patientPhone.length < 10) {
            document.getElementById('bookingResult').innerHTML = `<div class="alert alert-danger">Vui lòng nhập số điện thoại hợp lệ (ít nhất 10 số)</div>`;
            return;
        }

        const data = {
            patient_name: patientName,
            patient_email: patientEmail,
            patient_dob: patientDob,
            patient_phone: patientPhone,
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
        .then(response => {
            if (!response.ok) {
                throw new Error('Lỗi server: ' + response.status);
            }
            return response.json();
        })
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
                document.getElementById('patientDob').value = '';
                document.getElementById('patientPhone').value = '';
            } else {
                document.getElementById('bookingResult').innerHTML = `<div class="error-card">❌ Lỗi: ${data.error}</div>`;
            }
        })
        .catch(err => {
            showLoading(false);
            document.getElementById('bookingResult').innerHTML = `<div class="error-card">❌ Lỗi: ${err.message}</div>`;
            console.error('Error:', err);
        });
    }
</script>
</body>
</html>
'''

# ========== FLASK ROUTES ==========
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
    symptom = request.args.get('symptom', 'sốt')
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
    try:
        data = request.json
        patient_name = data.get('patient_name')
        patient_email = data.get('patient_email')
        patient_dob = data.get('patient_dob', '')
        patient_phone = data.get('patient_phone', '')
        doctor_id = data.get('doctor_id')
        date = data.get('date')
        time_slot = data.get('time_slot')
        symptom = data.get('symptom')

        if not all([patient_name, patient_email, patient_phone, doctor_id, date, time_slot]):
            return jsonify({'success': False, 'error': 'Thiếu thông tin bắt buộc'})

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
            'patient_dob': patient_dob,
            'patient_phone': patient_phone,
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
            clinic = next((c for c in clinics_data if c.get('clinic_id') == clinic_id), None)
            clinic_name = clinic.get('name', 'Phòng khám') if clinic else 'Phòng khám'
            doctor_name = doctor.get('name', 'Bác sĩ')
            
            subject = f"Nhắc lịch khám - {date} {time_slot}"
            html_body = build_appointment_email(
                patient_name=patient_name,
                patient_email=patient_email,
                patient_phone=patient_phone,
                patient_dob=patient_dob,
                doctor_name=doctor_name,
                clinic_name=clinic_name,
                date=date,
                time_slot=time_slot,
                symptom=symptom
            )
            if send_email_smtp(patient_email, subject, html_body):
                email_status = "Đã gửi thành công"
            else:
                email_status = "Gửi thất bại"
        except Exception as e:
            email_status = f"Lỗi SMTP: {str(e)}"
            print(f"⚠️ Lỗi gửi email: {e}")

        return jsonify({
            'success': True,
            'appointment_id': appt_id,
            'patient_email': patient_email,
            'email_status': email_status
        })
    except Exception as e:
        print(f"❌ Lỗi api_book: {e}")
        return jsonify({'success': False, 'error': str(e)})

# ========== KHỞI ĐỘNG ==========
if __name__ == '__main__':
    print("=" * 50)
    print("🚀 KHỞI ĐỘNG MEDICAL BOOKING SYSTEM")
    print("=" * 50)
    
    if db:
        try:
            print("📤 Đồng bộ dữ liệu lên Firestore...")
            sync_clinics_to_firestore()
            sync_doctors_to_firestore()
            print("✅ Đã đồng bộ dữ liệu từ CSV lên Firestore")
        except Exception as e:
            print(f"⚠️ Lỗi đồng bộ Firestore: {e}")
    
    print("=" * 50)
    print("🌐 Mở trình duyệt: http://localhost:5000")
    print("✅ Sử dụng file clinics.csv và doctor.csv có sẵn")
    print("✅ Kéo thả marker trên bản đồ")
    print("✅ Email HTML đẹp mắt")
    print("=" * 50)
    
    app.run(debug=True, host='0.0.0.0', port=5000)
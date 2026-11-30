# 🍅 agrichain-agentic-ai (v2.3 — Multi-Company & Port `8000–8005` + Selective-LLM Hybrid)

**Smart Agriculture & Food Supply Chain — *Heterogeneous Multi-Enterprise & Multi-Company Agentic AI Ecosystem* (10 Partner Companies across 5 Enterprise Tiers · 6 Decoupled FastAPI Ports `8000–8005` · 3 Cognitive LLM Agents + 3 Deterministic ML/Optimization Agents)**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph%20StateGraph-1F4E79)
![Optimization](https://img.shields.io/badge/Optimization-PuLP%20MILP--FEFO%20%2B%20OR--Tools%20VRPTW-2B6CB0)
![Tests](https://img.shields.io/badge/Pytest-20%2F20%20Passed-2E7D32)
![Ports](https://img.shields.io/badge/Services-6%20Ports%20(8000--8005)-0F766E)
![Standards](https://img.shields.io/badge/Standards-A2A%20%7C%20FIPA--ACL%20%7C%20GS1%20EPCIS%202.0%20%7C%20NIST%20AI%20RMF%201.0-0F766E)

> **Program Studi:** Magister Kecerdasan Artifisial  
> **Mata Kuliah:** Agent Enterprise  
> **Laporan Lengkap v2.3 (Bab 1–11 + Q&A):** [`Markdown (v2.3 Terbaru)`](./Laporan_Bab1_11_Smart_Agriculture_Agentic_AI.md) · [`PDF`](./Laporan_Bab1_11_Smart_Agriculture_Agentic_AI.pdf) · [`DOCX`](./Laporan_Bab1_11_Smart_Agriculture_Agentic_AI.docx)  
> **Slide Presentasi Kelompok (14 Slide, 4 Presenter):** [`Presentasi_AgriChain_Agentic_AI_v2.1.pptx`](./Presentasi_AgriChain_Agentic_AI_v2.1.pptx) · [`PDF`](./Presentasi_AgriChain_Agentic_AI_v2.1.pdf)

---

## Tim Penyusun & Pembagian Tugas

| No | Nama Anggota | NIM | Enterprise / Lapis Tanggung Jawab |
| :---: | :--- | :---: | :--- |
| 1 | **M. Al lail Qadrillah** | `26/590736/PPA/07413` | **Koperasi Tani** (`AGT-02`) |
| 2 | **Dimas Prabowo** | `26/590092/PPA/07382` | **ColdChain Logistics** (`AGT-04`) |
| 3 | **Monanta Alfiareza** | `26/591492/PPA/07455` | **AgroFarm** (`AGT-01`) |
| 4 | **Frans Alwan Purba** | `25/563545/PPA/07116` | **FreshFood Processing** (`AGT-03`), **SuperMart** (`AGT-05`), & **Global Orchestration** (`AGT-06`) |

---

## Ringkasan Proyek & Arsitektur v2.3 (Multi-Company · Port `8000–8005` · Selective-LLM Hybrid)

`agrichain-agentic-ai` mengoordinasikan **5 jenis enterprise dengan banyak perusahaan mitra independen per jenis (10 perusahaan terdaftar + 1 Pusat Kendali Global)** menggunakan **6 service FastAPI independen (Opsi 2: port `8000–8005`)** dan **6 agen otonom** berarsitektur **Selective 3-LLM Hybrid** — **LLM hanya diterapkan pada 3 agen kognitif** (**Koperasi Tani**, **FreshFood Processing**, dan **Global Control Center**), sedangkan 3 agen operasional berjalur kritis deterministik (**AgroFarm**, **ColdChain Logistics**, dan **SuperMart**) dieksekusi murni sebagai **Deterministic ML + Rule/Optimization Engine (`0 token LLM`, `~8–14 ms`, bebas halusinasi)** dengan prinsip **Zero-Direct-DB-Access (*Data Sovereignty*)** dan isolasi lintas perusahaan kompetitor (`403 Forbidden`).

### Peningkatan Terbaru v2.3 (Multi-Company & Pemisahan Port Opsi 2)
1. **Pemisahan `enterprise_type` vs `company_id` (`src/protocols/company_registry.py`):** Setiap jenis enterprise kini menampung banyak perusahaan independen dengan kapasitas, lokasi, harga privat, armada/PO, dan token `X-Scoped-Token` terpisah (**10 perusahaan mitra + 1 global orchestrator**).
2. **Pemisahan Port Per Jenis Enterprise (Opsi 2 — `8000–8005`):** Layanan API dipecah menjadi **6 FastAPI entrypoint independen** (plus agregator kompatibel `src/api/main.py`):

| Service | Port API | Entrypoint | Perusahaan Terdaftar (`company_id`) | Basis Data |
| :--- | :---: | :--- | :--- | :--- |
| **Orchestrator & Registry** | `8000` | `src.api.orchestrator_app:app` | `agrichain_global` (*Pusat Kendali AgriChain*) | Redis (`6379`) + SHA-256 Audit |
| **AgroFarm Service** | `8001` | `src.api.agrofarm_app:app` | `agrofarm_lembang` (`BLK-*`), `agrofarm_garut` (`GRT-*`) | PostgreSQL (`5432`) + `company_id` |
| **Koperasi Service** | `8002` | `src.api.koperasi_app:app` | `koperasi_tani_barat` (*Priangan*), `koperasi_tani_timur` (*Merapi*) | MySQL (`3306`) + `company_id` |
| **FreshFood Service** | `8003` | `src.api.freshfood_app:app` | `freshfood_bdg` (2.000+500 kg), `freshfood_sby` (1.500+400 kg) | MongoDB (`27017`) + `company_id` |
| **ColdChain Service** | `8004` | `src.api.coldchain_app:app` | `coldchain_prima` (`V001–V004`), `coldchain_segar` (*Nusantara*, `N001–N003`) | TimescaleDB (`5433`) + `company_id` |
| **SuperMart Service** | `8005` | `src.api.supermart_app:app` | `supermart_jkt` (Jabodetabek), `supermart_bdg` (Bandung Raya) | MySQL (`3307`) + `company_id` |

3. **Isolasi Lintas Kompetitor (`403 Forbidden`), Multi-Supplier Split Order & HITL per Perusahaan:** Permintaan satu perusahaan untuk membaca/mengubah data kompetitor di tier yang sama ditolak di server (`403`); solver `solve_multi_company_milp_fefo` mendukung *split order* lintas kebun & pabrik; serta eskalasi HITL menghasilkan item persetujuan spesifik per `company_id` terdampak.
4. **Stakeholder Portal Multi-Perusahaan (`src/portal/app.py`, Streamlit `1.67.0`):** Dilengkapi dialog pemilihan perusahaan saat mengklik diagram alur, tab **Akses Langsung per Perusahaan**, dropdown ***Company Switcher*** di sidebar, pemilih perusahaan per tier di menu *Operasional Mitra* (Global), serta routing otomatis ke port `8000–8005`.

### Peningkatan Sebelumnya Versi 2.0 → 2.2
1. **Pilar 1 — Arsitektur, Kontrak Data & *Server-Side RBAC*:** Standarisasi suhu aman tomat **`7,0–12,0°C`** lintas modul, pelacakan *canonical cross-enterprise lineage* (`block_id → lot_id → qc_doc_id → shipment_id → trip_id → vehicle_id → po_ref`), redaksi data privat di **server FastAPI** berbasis header `X-Scoped-Token`, serta rantai audit kriptografi **SHA-256** (*concurrency-safe*).
2. **Pilar 2 — Pendalaman AI Lokal (`AGT-01` AgroFarm v2 & `AGT-04` ColdChain v2):**
   - **AgroFarm v2 (`rf-v2.0`):** Random Forest 250 pohon + fitur **NDVI** + **80% Quantile Prediction Interval (`p10–p90`)** + *Feature Importance* + pembanding *baseline* (*Hist Mean* & *Linear Reg*) + *Crop Monitoring Deviation Engine* (**14 hari ± 2σ**) + *Sensor Outage Safety Fallback* (offline ≥ 3 hari → `FALLBACK_HISTORICAL_MEAN`) + skenario **`EXTREME_RAIN`** (jendela panen maju `-2 hari`).
   - **ColdChain v2 (`iforest-vrptw-v2.0`):** Google OR-Tools **VRPTW (*Time Windows*)** dengan 4 skenario (`NORMAL`, `ROAD_DISRUPTION`, `VEHICLE_BREAKDOWN`, `COLD_STORAGE_DROP`) & koordinat geospasial Yogyakarta/Sleman/Bantul + **XGBoost ETA Regressor** (`MAE 7,66 menit`) + deteksi anomali suhu **Isolation Forest** berbasis SOP `7–12°C`.
3. **Pilar 3 — *Decoupled FastAPI Multi-Enterprise Gateway v2.1 (Full 5-Enterprise Parity, 20 Endpoint)*:** Endpoint REST lokal lengkap untuk **seluruh 5 enterprise** — AgroFarm (`/monitoring`, `/predict`), Koperasi (`/price-forecast`), FreshFood (`/qc-inspect`, `/schedule`), ColdChain (`/fleet` & `/shipments` CRUD, `/vrptw`, `/eta`), SuperMart (`/forecast-7d`, `/po` CRUD, `/goods-receipt-sla`), *Server-Side Privacy Data Explorer*, serta LangGraph Orchestrator dengan *Closed-Loop Handshakes* (VRPTW *dynamic dock sync*, *QC Feedback → AgroFarm*, *7-Day Demand Horizon → Hulu*, *Flash-Promo Absorption*, & *Goods Receipt SLA*).
4. **Pilar 4 — *Demo-Ready Role-Adaptive Enterprise Cockpit v2.1 (High-Contrast Light Mode)*:** UI terpisah via HTTP (`ApiBridge` + `X-Scoped-Token`), tema **Light Mode berkontras tinggi** (`.streamlit/config.toml` + WCAG AAA `#0F172A` di atas `#F8FAFC`/`#FFFFFF`), *dedicated workspace* untuk **seluruh 6 peran** (1 stakeholder utama per enterprise + 1 operator global), **Mode Presentasi 1-Klik Storyboard** per presenter kelompok, **Live 5-Enterprise Closed-Loop Strip**, **Side-by-Side Live RBAC Proof** (1 layar: Global 🔒 REDACTED vs Owner 🔓 UNLOCKED), **Auto-Sync skenario ke modul lokal**, **5 UI State Wajib**, **HITL Quick-Action Bar & Impact-Preview Console**, dan **Peta Geospasial VRPTW Interaktif**.

| ID Agen | Enterprise / Layer | Primary Stakeholder (1 per Enterprise) | Model Domain AI / Optimasi (v2.2) | Mesin Penalaran / LLM | Basis Data Lokal |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `AGT-01` | **AgroFarm** | **Farm Manager** | Random Forest 250 Trees + NDVI + 80% Quantile PI + 14d ± 2σ Monitor | **No LLM** *(Deterministic ML + Rules · 0 token)* | PostgreSQL (`agrofarm_pg.sqlite`) |
| `AGT-02` | **Koperasi Tani** | **Cooperative Manager** | LightGBM + Contract Net Auction | **Groq Llama 3.3 70B *(Free)*** / Claude 3.5 Sonnet *(LLM Negosiasi)* | MySQL (`koperasi_mysql.sqlite`) |
| `AGT-03` | **FreshFood Processing** | **Quality Control & Production Manager** | 2D-Conv Visual CNN + Food Safety Hard-Block + FEFO | **Google Gemini 2.5 Flash *(Free)*** *(Multimodal VLM)* | MongoDB (`freshfood_tomato_qc.json` + RGB NPZ) |
| `AGT-04` | **ColdChain Logistics** | **Fleet & Cold Chain Manager** | Isolation Forest (7–12°C) + XGBoost ETA + OR-Tools VRPTW | **No LLM** *(Deterministic Edge ML + VRPTW · 0 token)* | TimescaleDB (`coldchain_timescaledb.sqlite`) |
| `AGT-05` | **SuperMart** | **Purchasing Manager** | XGBoost 7-Day + Newsvendor PO + Goods Receipt SLA | **No LLM** *(Deterministic ML + Policy Rules · 0 token)* | MySQL (`supermart_mysql.sqlite`) |
| `AGT-06` | **Global Control Center** | **Global Control Center Operator** | MILP-FEFO Solver (PuLP / CBC) + Cross-Enterprise Lineage | **Groq GPT-OSS-120B *(Free)*** / GPT-4o *(LangGraph Orchestrator)* | Redis + SHA-256 Audit Trail |

---

## Galeri Screenshot Aplikasi Aktual (v2.3 — Multi-Company Portal & 6 Port `8000–8005`)

### 0. Multi-Company Sign-In Portal (`:8501`) — Diagram Alur & Akses Langsung 10 Perusahaan (`8001–8005`)
![Multi-Company Stakeholder Portal Login](./docs/screenshots/08_multi_company_login_portal.png)

### 1. Global Control Center (`:8000`) — 6/6 Port Aktif, KPI Ekosistem, & Status 5 Tier Mitra
![Global Control Center](./docs/screenshots/01_global_control_center.png)

### 2. LangGraph Decision Trace, Log Audit SHA-256 & Status Agen AI
![Decision Trace, Lineage and Audit Trail](./docs/screenshots/02_decision_trace_audit.png)

### 3. Modul AgroFarm (`AgroFarm Lembang :8001`) — Pemantauan NDVI 14d ± 2σ, Company Switcher & Prediksi Panen
![AgroFarm v2 NDVI and PI80](./docs/screenshots/03_agrofarm_v2_ndvi_pi80.png)

### 4. Modul ColdChain (`ColdChain Prima :8004`) — Rute OR-Tools VRPTW, Armada & Company Switcher
![ColdChain v2 VRPTW Map and Telemetry](./docs/screenshots/04_coldchain_anomaly_cvrp.png)

### 5. Modul FreshFood (`FreshFood Surabaya :8003`) — Jadwal FEFO, Kapasitas Pabrik (1.500 kg) & Company Switcher
![FreshFood Koperasi SuperMart](./docs/screenshots/05_freshfood_koperasi_supermart.png)

### 6. Server-Side Privacy Data Explorer (`company_id` Tenant Isolation & RBAC Firewall)
![Server-Side Data Explorer and Privacy Firewall](./docs/screenshots/06_data_explorer_privacy.png)

### 7. FastAPI Global Orchestrator & Company Registry (`:8000/docs`, OAS 3.1)
![FastAPI Swagger Gateway v2.3](./docs/screenshots/07_fastapi_swagger_gateway.png)

---

## Hasil Evaluasi Empiris (Aktual dari Eksekusi Kode v2.1)

Seluruh angka terekam langsung dari [`src/models/train_all.py`](./src/models/train_all.py) (`results/ml_metrics.json`) dan [`src/experiments/run_experiments.py`](./src/experiments/run_experiments.py) (`results/experiment_results.json`, `seed = 42`, 30 siklus berpasangan per kondisi).

### 1. Kinerja 5 Model AI Domain Lokal & Optimasi (v2.1)
| Agen & Enterprise | Model | Hasil Uji Aktual (v2.1) | Target KPI | Status |
| :--- | :--- | :--- | :--- | :---: |
| `AGT-01` AgroFarm | Random Forest 250 Trees + NDVI + 80% PI | MAE **87,84 kg (6,83% mean)**, RMSE 114,47 kg, R² **0,9449**, PI80 Cov **91,67%** (unggul vs Hist Mean 421,47 kg & LinReg 125,00 kg) | MAE ≤ 10% | Lulus |
| `AGT-02` Koperasi Tani | LightGBM Regressor | MAE **Rp240,1/kg**, MAPE **4,28%**, R² **0,9853** | MAPE ≤ 8% | Lulus |
| `AGT-03` FreshFood | 2D-Conv Spatial-Spectral CNN | Accuracy **98,67%**, Macro-F1 **0,9878**, Reject Recall **100,0%** | Acc ≥ 90% | Lulus |
| `AGT-04` ColdChain | Isolation Forest (7–12°C) + XGBoost ETA + OR-Tools VRPTW | Anomaly F1 **95,32%** (Recall **100%**, AUC **1,0000**); ETA MAE **7,66 mnt** (MAPE **5,35%**); VRPTW 382 → 263 km (**-31,15%**, **0 TW violations**) | F1 ≥ 90%, Rute ≥ 10% | Lulus |
| `AGT-05` SuperMart | XGBoost Regression | MAE **26,71 kg**, MAPE **3,72%**, R² **0,9215** | MAPE ≤ 15% | Lulus |
| `AGT-06` Control Center | PuLP CBC MILP-FEFO | Normal & Disrupt Adaptive: FLR **0,0%**, OFR **100,0%**, solve **20,67 ms** | FLR ≤ 5%, OFR ≥ 95% | Lulus |

### 2. Perbandingan 4 Kondisi Eksperimen & 3 Studi Ablasi (30 Siklus Berpasangan)
| Global KPI | Kondisi 0: Siloed Baseline | Kondisi 1: Normal Agentic | Kondisi 2: Disrupt Tanpa Replan | Kondisi 3: Disrupt + Adaptive Replan | Dampak Adaptive (K3 vs K2) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Food Loss Rate (FLR, %)** | 13,38 ± 2,63 | **0,00 ± 0,00** | 15,47 ± 2,44 | **0,00 ± 0,00** | **-15,47 poin %** |
| **Order Fulfillment Rate (OFR, %)** | 98,72 ± 2,11 | 98,72 ± 2,11 | 92,92 ± 7,24 | **98,25 ± 2,79** | **+5,33 poin %** |
| **Total Supply Chain Cost (Rp Juta)** | 29,58 ± 1,25 | 29,52 ± 1,51 | 31,36 ± 1,78 | **29,06 ± 1,72** | **-Rp2,31 Jt (-7,35%)** |
| **Net Ecosystem Profit (Rp Juta)** | 21,74 ± 1,01 | **27,38 ± 1,16** | 20,21 ± 1,64 | **28,16 ± 1,51** | **+Rp7,94 Jt (+39,3%)** |
| **Jain's Fairness Index** | 0,9367 | **0,9607** | 0,8286 | **0,9332** | **+0,1046 (+12,6%)** |
| **Replanning Time (dtk)** | — | 2,50 ± 0,10 | — | **4,50 ± 0,09** | **< 5 detik** |
| **Privacy Leaks (Field Privat)** | 0 | **0** | 0 | **0** | **Zero Leak** |

- **Ablasi 1 (*Multi-Agent 6 Agen* vs *Single-Agent Monolitik*):** Menjaga **0 kebocoran data privat** (vs **15 field privat terekspos**), menaikkan *Jain's Fairness Index* dari **0,8355 → 0,9332**, serta lebih hemat biaya (`USD 10,20` vs `USD 20,60`).
- **Ablasi 2 (*Selective 3-LLM Hybrid* vs *All-LLM Homogeneous 6× GPT-4o*):** Menghemat biaya token **62,64%** (`USD 27,30` → `USD 10,20` per 1.000 siklus) dan mempercepat *replanning* **29,58%** (`6,39 s` → `4,50 s`; latensi lokal AgroFarm, ColdChain, dan SuperMart turun **-98,3% s.d. -99,5%** dengan `0 token`).
- **Ablasi 3 (*Neuro-Symbolic MILP-FEFO + Selective LLM* vs *Pure LLM*):** Menurunkan pelanggaran kendala dari **100,0% → 0,0%** dan menekan FLR dari **1,52% → 0,00%**.

![Perbandingan Kinerja Ekosistem pada 4 Kondisi Eksperimen](./results/figures/fig_9_1_conditions.png)
![Hasil Tiga Studi Ablasi Arsitektur Multi-Agent](./results/figures/fig_9_2_ablation_comparison.png)
![Analisis Biaya Token dan Latensi per Agen](./results/figures/fig_9_3_agent_cost_latency.png)

---

## Petunjuk Menjalankan di Visual Studio Code (VS Code)

Proyek ini sudah dilengkapi konfigurasi siap pakai di [`.vscode/launch.json`](./.vscode/launch.json) dan [`.vscode/tasks.json`](./.vscode/tasks.json):

1. **Buka Folder Proyek di VS Code:**
   - Pilih `File` → `Open Folder...` lalu pilih folder `agrichain-agentic-ai` (atau ekstrak `agrichain-agentic-ai_submission.zip`).
2. **Pilih Python Interpreter (Python 3.11+):**
   - Tekan `Ctrl + Shift + P` → ketik `Python: Select Interpreter` → pilih Python 3.11+ (atau virtual environment `.venv`).
3. **Instal Dependensi:**
   - Buka Terminal (`Ctrl + ~`) atau jalankan Task `AgriChain: Install Requirements`:
     ```bash
     pip install -r requirements.txt
     ```
4. **Jalankan Server Multi-Port Opsi 2 (`8000–8005`) + Stakeholder Portal (`8501`):**
   - **Cara 1 — Skrip Otomatis 1 Perintah (Direkomendasikan):**
     ```powershell
     # Windows PowerShell (menyalakan port 8000-8005 + Streamlit Portal di :8501)
     .\deploy\start_local.ps1
     ```
     ```bash
     # Linux / macOS / Docker (menyalakan port 8000-8005 + Portal)
     bash deploy/start.sh
     ```
   - **Cara 2 — Menjalankan Masing-Masing Port Secara Manual:**
     ```bash
     python -m uvicorn src.api.orchestrator_app:app --port 8000
     python -m uvicorn src.api.agrofarm_app:app     --port 8001
     python -m uvicorn src.api.koperasi_app:app     --port 8002
     python -m uvicorn src.api.freshfood_app:app    --port 8003
     python -m uvicorn src.api.coldchain_app:app    --port 8004
     python -m uvicorn src.api.supermart_app:app    --port 8005

     # Stakeholder Portal Multi-Perusahaan (otomatis routing ke port 8000-8005)
     python -m streamlit run src/portal/app.py --server.port 8501
     ```
   - **Cara 3 — Mode Ringkas 1-Port Gateway (kompatibel VS Code `F5`):**
     ```bash
     python -m uvicorn src.api.main:app --reload --port 8000
     python -m streamlit run src/portal/app.py --server.port 8501
     ```
5. **Jalankan Pengujian & Reproduksi Eksperimen:**
   ```bash
   # Pengujian otomatis penuh (20/20 PASSED: 15 ekosistem inti + 5 multi-company & isolasi 6 port 8000-8005)
   pytest tests/test_ecosystem.py tests/test_multi_company.py -v

   # Verifikasi koneksi 3-LLM eksternal gratis (Groq + Google Gemini + fallback lintas provider)
   python src/llm/test_free_llms.py

   # Latih ulang 5 model ML v2.1 (termasuk NDVI 80% PI & XGBoost ETA + VRPTW)
   python src/models/train_all.py

   # Jalankan seluruh eksperimen Bab 9 (4 kondisi x 30 siklus + 3 ablasi + 3 grafik)
   python src/experiments/run_experiments.py
   ```
6. **Aktivasi Mode LIVE 3-LLM Eksternal 100% Gratis (Tanpa Kartu Kredit):**
   - Daftar & ambil kunci gratis (tanpa kartu kredit):
     - **Groq Cloud** (`AGT-02 Koperasi` → `llama-3.3-70b-versatile`, `AGT-06 Global` → `openai/gpt-oss-120b`): `https://console.groq.com/keys`
     - **Google AI Studio** (`AGT-03 FreshFood` → `gemini-2.5-flash`): `https://aistudio.google.com/apikey`
     - *(Opsional cadangan)* **OpenRouter Free Tier**: `https://openrouter.ai/keys`
   - Salin `.env.example` menjadi `.env` (file `.env` sudah masuk `.gitignore`), set `LLM_EXECUTION_MODE=LIVE`, lalu tempelkan `GROQ_API_KEY` dan `GEMINI_API_KEY` *(mengisi 1 kunci saja sudah mengaktifkan seluruh 3 agen LLM melalui cross-provider fallback otomatis)*.
   - Uji koneksi dengan `python src/llm/test_free_llms.py`, lalu *restart* FastAPI & Streamlit — banner atas otomatis menampilkan **`⚡ 3-LLM LIVE (Free API)`**. Agen AgroFarm, ColdChain, dan SuperMart tetap berjalan 100% lokal deterministik (`0 token`).

---

## Panduan Alur Demo Presentasi Kelompok (Mode Storyboard 1-Klik)

Dashboard dilengkapi **`🎬 Mode Presentasi (1-Klik Storyboard)`** di baris paling atas, **Live Closed-Loop 5-Enterprise Strip**, **Side-by-Side Live RBAC Proof**, dan tombol **`🔄 Reset`** di *sidebar* sehingga keempat anggota kelompok dapat mendemokan bagian masing-masing secara mulus:

1. **`1️⃣ Al · Koperasi` (`M. Al lail Qadrillah — AGT-02`):**
   - Otomatis masuk sebagai *Cooperative Manager* (`NORMAL`), menampilkan *LightGBM Price Forecast* + *Contract Net Auction*, lalu buka tab **`Koperasi Local DB Explorer`** untuk menampilkan bukti *Side-by-Side* 1-layar (`Token Global → 🔒 REDACTED` vs `Token Koperasi → floor_price_rp 🔓 UNLOCKED`).
2. **`2️⃣ Monanta · AgroFarm` (`Monanta Alfiareza — AGT-01`):**
   - Otomatis masuk sebagai *Farm Manager* (`EXTREME_RAIN`): tabel deviasi **NDVI 14-Hari ± 2σ** (`BLK-11` hujan 96 mm → panen maju `-2 hari`), simulator **RF + 80% Quantile PI** yang tersinkron otomatis, serta sinyal masuk *Flash-Promo SuperMart* (`+300 kg`). *(Bisa juga diuji `SENSOR_OUTAGE` untuk `FALLBACK_HISTORICAL_MEAN`.)*
3. **`3️⃣ Dimas · ColdChain` (`Dimas Prabowo — AGT-04`):**
   - Otomatis masuk sebagai *Fleet & Cold Chain Manager* (`COLD_STORAGE_FAILURE`): **Peta Geospasial OR-Tools VRPTW** otomatis tersinkron ke skenario `COLD_STORAGE_DROP` & *dock window* FreshFood/SuperMart (`0` pelanggaran TW), ditambah tab **Fleet/Shipments CRUD** serta **XGBoost ETA & Monitor 7–12°C**.
4. **`4️⃣ Frans · FreshFood` (`Frans Alwan Purba — AGT-03`):**
   - Otomatis masuk sebagai *QC & Production Manager* (`FOOD_SAFETY_FAIL`): galeri **CNN RGB 4-Kelas** berdampingan dengan **Simulator Hard-Block Lab API** (blokir mutlak `0 kg` ke pangan), tab **FEFO & Dock Window**, serta **QC Feedback → AgroFarm & Valorisasi Kompos/Biogas**.
5. **`5️⃣ Frans · SuperMart` (`Frans Alwan Purba — AGT-05`):**
   - Otomatis masuk sebagai *Purchasing Manager* (`DEMAND_SURGE`): **Proyeksi 7-Hari XGBoost (`H+1..H+7`)** ke hulu, tab **PO CRUD** (guardrail Grade C ditolak, substitusi Grade B ≤ 30% & `ceiling_price` terbuka lokal), serta tab **Goods Receipt SLA 7–12°C**.
6. **`6️⃣ Frans · Global HITL` (`Frans Alwan Purba — AGT-06`) & Swagger 20 Endpoint:**
   - Otomatis masuk sebagai *Global Control Center Operator* (`COMPOUND`): tampilkan **Live 5-Enterprise Closed-Loop Strip**, grafik **Sankey & Decision Shift** *above-the-fold*, klik **`✅ Approve & Commit`** pada *HITL Quick Bar*, verifikasi rantai **SHA-256 (`VERIFIED ✅`)** & telemetri *Selective 3-LLM Hybrid* di tab *Trace, Lineage & Audit*, serta tunjukkan `http://127.0.0.1:8000/docs` (**20 endpoint**) & `pytest tests/test_ecosystem.py -v` (**15/15 PASSED**).

---

## *Endpoint* FastAPI Multi-Enterprise & Multi-Company Services v2.3 (`8000–8005` & `src/api/main.py`)

| Method | Port | Endpoint | Fungsi |
| :---: | :---: | :--- | :--- |
| `GET` | `8000–8005` | `/api/v1/health` | Status layanan per port, daftar `companies_served`, SOP suhu (`7,0–12,0°C`), & validasi SHA-256 |
| `GET` | `8000` | `/api/v1/companies` | Direktori **Company Registry** seluruh 10 perusahaan mitra (dikelompokkan per tier & port) |
| `GET` | `8000` | `/api/v1/services/health` | Pemeriksaan status live seluruh **6 service port (`8000–8005`)** secara serentak |
| `GET` | `8000–8005` | `/.well-known/agent.json` | A2A *Agent Discovery Cards* dilengkapi port layanan & daftar perusahaan |
| `GET` | `8000` | `/api/v1/enterprises/{enterprise_id}/status` | Status *local microservice*, daftar perusahaan di tier, DB lokal, & metrik ML aktual |
| `GET` | `8001` | `/api/v1/agrofarm/monitoring` · `/companies` | Pemantauan 14 hari ± 2σ per `company_id` (`agrofarm_lembang` `BLK-*` vs `agrofarm_garut` `GRT-*`) |
| `POST` | `8001` | `/api/v1/agrofarm/predict` | Prediksi panen RF + NDVI + 80% Quantile PI terisolasi per perusahaan kebun |
| `POST` / `GET` | `8002` | `/api/v1/koperasi/price-forecast` · `/quotes` | Prediksi harga pasar LightGBM + *Server-Side Floor Price Redaction* per koperasi |
| `POST` | `8003` | `/api/v1/freshfood/qc-inspect` | Uji *Food Safety Hard-Block* + *QC Feedback → AgroFarm* + *Valorization* per pabrik |
| `POST` | `8003` | `/api/v1/freshfood/schedule` | Penjadwalan lini FEFO per pabrik (`freshfood_bdg` 2.000 kg vs `freshfood_sby` 1.500 kg) + *Dock Window* |
| `GET` / `POST` | `8004` | `/api/v1/coldchain/fleet` · `/shipments` | Master armada & inbox kiriman terisolasi per `company_id` (`coldchain_prima` vs `coldchain_segar`) |
| `POST` | `8004` | `/api/v1/coldchain/vrptw` · `/eta` | Optimasi rute OR-Tools **VRPTW** & **XGBoost ETA Regressor** per perusahaan logistik |
| `GET` | `8005` | `/api/v1/supermart/forecast-7d` | *Rolling forecast* 7 hari XGBoost + *Server-Side Ceiling Redaction* per perusahaan ritel |
| `GET` / `POST` | `8005` | `/api/v1/supermart/po` · `/goods-receipt-sla` | CRUD *Purchase Order* & verifikasi SLA suhu `7–12°C` terisolasi per `company_id` |
| `GET` | `8000–8005` | `/api/v1/data-explorer/{enterprise_id}/{table_name}` | Query DB lokal multi-tenant dengan **Server-Side Redaction** & blokir lintas kompetitor (`403`) |
| `POST` | `8000` | `/api/v1/orchestrator/run-cycle` | 1 siklus LangGraph + `multi_company_plan` (*split order*) + `company_hitl_approvals` + `lineage` |
| `POST` | `8000` | `/api/v1/orchestrator/hitl/{cycle_id}/approve` · `/reject` | Persetujuan/penolakan HITL **Global maupun per `company_id`** (hash SHA-256) |
| `GET` | `8000` | `/api/v1/audit/trail` | Mengambil catatan *hash-chained audit trail* terbaru + status verifikasi kriptografi |

---

## Struktur Repositori

```text
agrichain-agentic-ai/
├── .streamlit/
│   └── config.toml                      # Tema Light Mode berkontras tinggi
├── .vscode/
│   ├── launch.json                      # Konfigurasi Run & Debug VS Code
│   └── tasks.json                       # Task otomatis VS Code
├── config/settings.py                   # Registri Selective 3-LLM + 3 Deterministic ML, URL 6 Port (8000-8005), SOP 7–12°C
├── deploy/
│   ├── start.sh                         # Launcher Linux/Docker untuk 6 port API (8000-8005) + Portal
│   └── start_local.ps1                  # Launcher Windows PowerShell untuk 6 port API (8000-8005) + Portal (:8501)
├── src/
│   ├── data/                            # Generator 19.575 rekaman + 3.000 citra RGB + Adapter multi-tenant (`company_id`)
│   ├── protocols/                       # CompanyRegistry (10 perusahaan), A2A/FIPA-ACL/EPCIS 2.0, RBAC Firewall, SHA-256 Audit
│   ├── models/                          # 5 model ML + `solve_milp_fefo` & `solve_multi_company_milp_fefo` (split-order)
│   ├── llm/                             # System Prompts (3 Agen LLM), Free-Tier Router (Groq/Gemini/OpenRouter), & test_free_llms.py
│   ├── agents/                          # Base/Enterprise Agents (per `company_id`) + LangGraph Orchestrator v2.3
│   ├── api/                             # 6 Service Opsi 2 (`orchestrator_app` :8000 .. `supermart_app` :8005), `common.py`, & `main.py`
│   ├── portal/                          # Stakeholder Portal Multi-Perusahaan (Streamlit 1.67, Company Switcher, Routing 8000-8005)
│   ├── experiments/run_experiments.py   # Benchmark 4 Kondisi x 30 siklus + 3 Ablasi + 3 Failure Cases
│   └── dashboard/app.py                 # Cockpit presentasi v2.2 (legacy storyboard view)
├── tests/
│   ├── test_ecosystem.py                # 15 Automated Core Ecosystem, Closed-Loop, Selective-LLM & RBAC Tests
│   └── test_multi_company.py            # 5 Automated Option-2 6-Port, Cross-Company Isolation (403), Split-Order & Per-Company HITL Tests
├── docs/screenshots/                    # Screenshot aplikasi & FastAPI Swagger UI
├── data/                                # Dataset dummy tergenerasi & 5 database lokal terisolasi
├── results/                             # Model terlatih (.pkl), metrik JSON, audit_trail.jsonl, & grafik Bab 9
├── docker-compose.yml                   # Stack PostgreSQL 16, MySQL 8, MongoDB 7, TimescaleDB, Redis 7
├── Laporan_Bab1_11_Smart_Agriculture_Agentic_AI.{md,docx,pdf}    # Laporan Lengkap Bab 1–11 + Q&A (MD v2.3)
└── Presentasi_AgriChain_Agentic_AI_v2.1.{pptx,pdf}               # Slide Presentasi Kelompok (14 slide, 4 presenter)
```

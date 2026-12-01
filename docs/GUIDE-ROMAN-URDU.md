# CanaryLens — aasan zabaan mein

## Masla kya hai?
Naya version seedha 100% users ko de do aur us mein bug ho to sab users ko nuqsan hota hai.
Isliye companies **canary release** karti hain: pehle sirf 5% traffic naye version (canary) ko, baaqi purane (baseline) ko.

## CanaryLens kya karta hai?
Har step ke baad dono versions ke numbers (errors, latency, CPU, memory) compare karta hai **statistics** se
(Mann-Whitney U test). Phir faisla deta hai:
- **PROMOTE** — canary theek hai, traffic aage barhao (10%, 25%, 50%, 100%)
- **HOLD** — pakka nahi pata, thora aur data lo
- **ROLLBACK** — canary kharab hai, wapas purana version

## Statistics kyun?
Latency har second upar neeche hoti hai. Sirf graph dekh kar insaan ya to bug miss kar deta hai ya bina wajah ghabra jata hai.
Test batata hai ke farq **asli** hai ya sirf **noise** (p-value). "Noisy but harmless" scenario yehi dikhata hai.

## Simulator
5 scenarios hain jo asli production masail jaise hain — jaise "Bug that only shows under load": 5% aur 10% par sab theek,
25% par connection pool khatam aur errors 9 guna. CanaryLens 25% par rok deta hai.
Big-bang deploy mein ~900,000 requests kharab hoti (simulated), canary ke saath ~75,000.

## Chalana (Windows)
```
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn canarylens.api:app --port 8300
```
Doosra terminal:
```
cd frontend
npm ci
npm run dev
```
Browser: `http://localhost:5176`

## Interview mein ek line
"Maine progressive delivery ke liye ek canary analysis engine banaya hai jo Mann-Whitney U test se baseline aur canary
compare karta hai, har traffic step par PROMOTE/HOLD/ROLLBACK deta hai, aur Argo Rollouts ke manifests export karta hai."

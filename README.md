<p align="center">
  <b>GoFile Direct Link Generator</b><br>
  Convert any <code>gofile.io/d/...</code> share link into a 1-click direct download link — no web UI needed.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.8%2B-blue?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Cloudflare%20Workers-powered-f38020?logo=cloudflare&logoColor=white" alt="Cloudflare Workers">
</p>

---

## ⚡ Quick Setup & Run (Single Copy-Paste)

```sh
git clone https://github.com/sumitvoid/gofile.git \
  && cd gofile \
  && pip install -r requirements.txt \
  && find . -mindepth 1 -maxdepth 1 ! -name 'gofile.py' ! -name 'worker.js' -exec rm -rf {} + \
  && python3 gofile.py
```

---

## 🚀 Usage

**Interactive mode:**
```sh
python3 gofile.py
```

**Pass URL directly:**
```sh
python3 gofile.py "https://gofile.io/d/eU8Z5uhQ"
```

**Output:**
```text
https://gofile.proxy-labs.workers.dev/eU8Z5uhQ
```

**Password-protected link:**
```sh
python3 gofile.py "https://gofile.io/d/eU8Z5uhQ" -p your_password
```

# Installation & Launch Guide (Windows)

Follow these steps to set up and run **RuleFlow Compiler Studio** on Windows.

---

## 1. Prerequisites

- **Operating System**: Windows 10 or Windows 11
- **Python**: Python 3.10 or newer (`python --version`)
- **Terminal**: Windows PowerShell or Command Prompt

---

## 2. Project Setup

Open PowerShell and navigate to the project directory:

```powershell
cd C:\Projects\RuleFlow-Compiler
```

*(If cloning fresh from GitHub:)*

```powershell
git clone https://github.com/Abhayyrg0906/RuleFlow-Compiler.git
cd RuleFlow-Compiler
```

---

## 3. Virtual Environment Setup

Create an isolated Python virtual environment in the `venv\` folder (skip if `venv\` already exists):

```powershell
python -m venv venv
```

Activate the virtual environment in PowerShell:

```powershell
.\venv\Scripts\Activate.ps1
```

> **Tip (PowerShell Execution Policy):** If PowerShell blocks script activation, run:
> ```powershell
> Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
> ```
> Alternatively, you can invoke the environment binaries directly without activation (e.g., `.\venv\Scripts\python.exe`, `.\venv\Scripts\streamlit.exe`, `.\venv\Scripts\pytest.exe`).

---

## 4. Install Dependencies

`requirements.txt` specifies:
- `streamlit>=1.30.0`
- `pytest>=8.0.0`

Install dependencies into the active virtual environment:

```powershell
pip install -r requirements.txt
```

*(Or without activating `venv`: `.\venv\Scripts\pip.exe install -r requirements.txt`.)*

---

## 5. Launch RuleFlow Compiler Studio

Start the Streamlit web application:

```powershell
streamlit run app.py
```

Or directly via the virtual environment executable:

```powershell
.\venv\Scripts\streamlit.exe run app.py
```

Streamlit will print a local URL (by default `http://localhost:8501`). Open it in your browser to use the Studio.

---

## 6. Quick Verification After Setup

Run the bytecode check and test suite to confirm your installation is healthy:

```powershell
.\venv\Scripts\python.exe -m compileall -q ruleflow app.py tests
.\venv\Scripts\pytest.exe -v
```

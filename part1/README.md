# Part 1 — CloudCart: Prompt Management (A)

Steps to test Part 1A locally (you already created `venv`):

1. Activate the virtual environment

```bash
source venv/bin/activate
```

2. Install dependencies (optional; Part A demo uses no external deps)

```bash
pip install -r requirementx.txt
```

3. Run the Part A demo

```bash
python -m part1.test_a
```

Files:
- `part1/a_bad_and_safe.py`: vulnerable `bad_prompt` and a safe `SimpleChatPromptTemplate` demo.
- `part1/test_a.py`: runnable demo showing before/after injection handling.

Next steps: implement Part 1B (input/output validators and safe agent) and Part 1C (YAML prompt versioning). Ask me to proceed and I'll implement them one-by-one with tests.

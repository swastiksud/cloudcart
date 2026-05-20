import sys
from pathlib import Path

project_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st
import json

from c_prompt_manager import PromptManager, set_current_symlink, simulate_llm, PROMPTS_DIR


def load_env():
    try:
        from dotenv import load_dotenv

        env_path = project_root / ".env"
        if env_path.exists():
            load_dotenv(env_path)
    except Exception:
        pass


def get_gemini_client():
    try:
        from config.geminin_llm import load_config, create_client

        cfg = load_config()
        return create_client(cfg)
    except Exception:
        return None


load_env()
client = get_gemini_client()

st.set_page_config(page_title="CloudCart — Part C (PromptManager)", layout="wide")
st.title("CloudCart — Part C: PromptManager & Versioned Prompts")

col1, col2 = st.columns([2, 1])

with col1:
    st.header("Prompt Registry")
    st.write("Current prompts dir:", PROMPTS_DIR)
    current_path = PROMPTS_DIR / "current.yaml"
    st.write("Current file (resolved):", str(current_path))

    if st.button("Load & Compile Prompt"):
        try:
            mgr = PromptManager()
            data = mgr.load(current_path)
            mgr.compile()
            st.success("Loaded and compiled prompt")
            st.markdown("**Metadata**")
            st.json(data.get("metadata", {}))
            st.markdown("**System Prompt**")
            sp = data.get("system_prompt")
            st.text(sp if isinstance(sp, str) else json.dumps(sp, indent=2))
            st.markdown("**Few-shot examples**")
            st.write(data.get("few_shot_examples") or [])
        except Exception as e:
            st.error(str(e))

    st.markdown("---")
    st.header("Invoke Prompt")
    customer_name = st.text_input("Customer name", value="John Doe")
    user_issue = st.text_area("Issue", value="Where is my order #1234?", height=160)

    use_gemini = st.checkbox("Use Gemini client if available", value=False)

    if st.button("Invoke Prompt"):
        try:
            mgr = PromptManager()
            mgr.load(current_path)
            mgr.compile()

            if use_gemini and client:
                def gemini_wrapper(prompt_text: str):
                    raw = client(prompt_text)
                    # return raw provider response; UI will extract
                    return raw

                out = mgr.invoke({"customer_name": customer_name, "user_issue": user_issue}, llm_callable=gemini_wrapper)
            else:
                out = mgr.invoke({"customer_name": customer_name, "user_issue": user_issue}, llm_callable=simulate_llm)

            st.subheader("Result")
            st.write("Status:", out.get("status"))
            st.write("Prompt version:", out.get("prompt_version"))
            st.markdown("**Response (extracted / raw)**")
            # try to pretty print if JSON
            resp = out.get("response")
            if isinstance(resp, str):
                try:
                    parsed = json.loads(resp)
                    st.json(parsed)
                except Exception:
                    st.text(resp)
            else:
                st.write(resp)

        except Exception as e:
            st.error(str(e))

with col2:
    st.header("Version Controls")
    st.markdown("Flip `current.yaml` to another version for testing the manager behavior.")
    if st.button("Switch to v1.1.0"):
        try:
            link = set_current_symlink("v1.1.0.yaml")
            st.success(f"Switched current.yaml → {link.name}")
        except Exception as e:
            st.error(str(e))

    if st.button("Restore v1.0.0"):
        try:
            link = set_current_symlink("v1.0.0.yaml")
            st.success(f"Restored current.yaml → {link.name}")
        except Exception as e:
            st.error(str(e))

    st.markdown("---")
    st.markdown("**Debug**")
    st.write("Gemini client available:", bool(client))
    st.write("PROMPTS_DIR exists:", PROMPTS_DIR.exists())

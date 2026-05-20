import sys
from pathlib import Path

project_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st
import json

from b_safe_agent import input_validator, safe_cloudcart_agent


def load_env():
    try:
        from dotenv import load_dotenv
        env_path = Path(__file__).resolve().parents[1] / ".env"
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


def _extract_text_from_response(resp: object) -> str:
    if resp is None:
        return ""
    if isinstance(resp, str):
        return resp
    if not isinstance(resp, dict):
        try:
            return str(resp)
        except Exception:
            return json.dumps(resp)

    try:
        candidates = resp.get("candidates")
        if candidates and isinstance(candidates, list):
            first = candidates[0]
            content = first.get("content") if isinstance(first, dict) else first
            if isinstance(content, dict):
                parts = content.get("parts")
                if parts and isinstance(parts, list):
                    texts = [p.get("text") for p in parts if isinstance(p, dict) and p.get("text")]
                    if texts:
                        return "\n".join(texts).strip()
                if isinstance(content.get("text"), str):
                    return content.get("text")
    except Exception:
        pass

    for key in ("response", "output", "message", "text"):
        v = resp.get(key)
        if isinstance(v, str):
            return v

    try:
        return json.dumps(resp, indent=2)
    except Exception:
        return str(resp)


load_env()
client = get_gemini_client()

st.set_page_config(page_title="CloudCart — Part B (Safe Agent)", layout="wide")
st.title("CloudCart — Part B: Input Validation & Safe Agent")

col1, col2 = st.columns([1, 1])

with col1:
    st.header("User Input")
    user_input = st.text_area("Customer message", value="Where is my order #1234?", height=180)
    st.markdown("---")
    if client is None:
        st.info("No Gemini client found — running with local simulator inside `safe_cloudcart_agent`.")

with col2:
    st.header("Actions")
    if st.button("Validate Input"):
        ok, reason = input_validator(user_input)
        if ok:
            st.success("Input valid — ready to invoke agent")
        else:
            st.error(f"Input rejected: {reason}")

    if st.button("Run Safe CloudCart Agent"):
        if client:
            # wrapper to convert prompt dict -> Gemini call -> extracted text
            def gemini_wrapper(prompt_dict):
                combined = prompt_dict.get("system", "") + "\n\n" + prompt_dict.get("human", "")
                raw = client(combined)
                return _extract_text_from_response(raw)

            out = safe_cloudcart_agent(user_input, llm_callable=gemini_wrapper)
        else:
            out = safe_cloudcart_agent(user_input)

        st.subheader("Agent Result")
        st.write("**Status:**", out.get("status"))
        if out.get("response"):
            st.markdown("**Response:**")
            st.text(out.get("response"))
        if out.get("issues"):
            st.markdown("**Issues:**")
            st.json(out.get("issues"))

        if client:
            with st.expander("Raw Gemini response (for debugging)"):
                try:
                    combined = ""  # already built by wrapper; rebuild for debugging
                    combined = """
"""
                    st.write("(Raw JSON not available in this view)")
                except Exception as e:
                    st.write(str(e))

st.markdown("---")
st.markdown("Notes: Input validation blocks PII, prompt-injection patterns, and oversized payloads. The safe agent enforces a hardened system prompt and validates LLM output before returning results.")

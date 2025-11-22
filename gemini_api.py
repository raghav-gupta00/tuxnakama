# gemini_api.py
import os
from datetime import datetime
from google import genai
from google.genai.types import HttpOptions
from google.genai import types
from dotenv import load_dotenv
import prompts

load_dotenv()

OUTPUT_DIR = os.path.expanduser("~/tux/outputs")
os.makedirs(OUTPUT_DIR, exist_ok=True)

MEMORY_FILE = os.path.expanduser("~/tux/memories.txt")

_client = genai.Client(http_options=HttpOptions(api_version="v1"))

def _get_client() -> genai.Client:
    return _client

def _response_text(response) -> str:
    # make sure to return string
    try:
        return response.text if hasattr(response, "text") else str(response)
    except Exception:
        return str(response)

def call_gemini(model: str, system_prompt: str, contents: str) -> str:
    
    client = _get_client()
    response = client.models.generate_content(
        model=model,
        contents=contents,
        config=types.GenerateContentConfig(system_instruction=system_prompt),
    )
    return _response_text(response)


def handle_translate(query: str) -> str:
    return call_gemini(
        model="gemini-2.5-flash-lite",
        system_prompt=prompts.translator_prompt,
        contents=query,
    )


def handle_email(query: str) -> str:
    resp_text = call_gemini(
        model="gemini-2.5-flash",
        system_prompt=prompts.email_prompt,
        contents=query,
    )

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"email_template_{ts}.txt"
    path = os.path.join(OUTPUT_DIR, filename)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(resp_text)

    return f"Done! Email saved at {os.path.abspath(path)}"


def handle_save(query: str) -> str:

    resp_text = call_gemini(
        model="gemini-2.5-flash",
        system_prompt=prompts.save_prompt,
        contents=query
    )

    # Save raw response to a single timestamped file
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"output_{ts}.txt"
    path = os.path.join(OUTPUT_DIR, filename)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(str(resp_text))

    return f"Done! Output saved at {os.path.abspath(path)}"


def handle_code(query: str) -> str:
    resp_text = call_gemini(
        model="gemini-2.5-flash",
        system_prompt=prompts.code_prompt,
        contents=query,
    )

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"code_{ts}.txt"
    path = os.path.join(OUTPUT_DIR, filename)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(resp_text)

    return f"Done! Code saved at {os.path.abspath(path)}"


def default_ask_gemini(query: str) -> str:
    memories = ""
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as file:
            memories = file.read()
    except Exception as e:
        print("Memory load fail", e)

    if memories:
        memory_section = f"\nPast memories from user:\n{memories}\n"
    else:
        memory_section = ""

    system_prompt = prompts.default_prompt + memory_section

    return call_gemini(
        model="gemini-2.5-flash-lite",
        system_prompt=system_prompt,
        contents=query,
    )


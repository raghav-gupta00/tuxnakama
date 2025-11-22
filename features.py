# features.py
import manual
import os
from datetime import datetime
import webbrowser
from urllib.parse import quote_plus


OUTPUT_DIR = os.path.expanduser("~/tux")
os.makedirs(OUTPUT_DIR, exist_ok=True)


def handle_help(args: str) -> str:
    return manual.HELP_TEXT


def handle_notes(note: str) -> str:
    note = note.strip()

    filename = "notes.txt"
    file_path = os.path.join(OUTPUT_DIR, filename)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    try:
      with open(file_path,"a") as notes:
          notes.write(f"\n\n=========={ts}==========")
          notes.write(f"\n {note}")

    except Exception as e:
        print("Note write failed", e)
        return "Note write failed."      

    return "Noted !"   


def handle_memories(memory: str) -> str:
    memory = memory.strip()

    filename = "memories.txt"
    file_path = os.path.join(OUTPUT_DIR, filename)

    try:
      with open(file_path,"a") as mem:
          mem.write(f"\n- {memory}")
    except Exception as e:
        print("Memory storage failed",e)
        return "Memory storage failed."

def handle_browse(arg: str) -> str:
    query = arg.strip()
    if not query:
        return "Usage: browse: <search terms or URL>"

    is_url = query.startswith("http://") or query.startswith("https://")

    if not is_url and "." in query and " " not in query:
 
        url = "https://" + query
    elif is_url:
        url = query
    else:

        base = "https://duckduckgo.com/?q="
        url = base + quote_plus(query)

    try:
        webbrowser.open_new_tab(url)
        return f"Opening in browser:\n{url}"
    except Exception as e:
        return f"Failed to open browser: {e}"


    
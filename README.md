# Hardware Q&A Assistant (Problem 2)

    question -> local LLM picks a tool -> fixed read-only command -> parser -> JSON -> LLM answer -> number check

## Run
    python3 hwbot.py              # Linux, with Ollama running
    python3 hwbot.py --no-llm     # keyword mode, prints structured data
    python3 hwbot.py --sample     # recorded sample data, works on any OS
    python3 -m unittest -v

## Design choices
- **Safety:** tools take no arguments. Commands are fixed argument lists, run without a shell. Unknown tool names are refused.
- **Permissions:** only `dmidecode -t 16` and `-t 17` need root. `setup_root.sh` grants exactly those two; the app never runs as root. Without it, the answer says slot data is unavailable.
- **Accuracy:** answers given without any tool call are replaced with "I don't know". Numbers not found in tool output are flagged. Errors are passed to the model as data.
- **Follow-ups:** the chat history is kept, so "and what about the GPU?" has context.
- **Portability:** a missing tool or unreadable file gives an error for that item only. `lscpu -J` / `lsblk -J` avoid parsing human-formatted tables. `LC_ALL=C` keeps output in English.
- **Privacy:** the model runs in Ollama on 127.0.0.1. Nothing leaves the machine.

## Limitations
- The number check catches invented figures, not wrong wording or a correct number used for the wrong thing.
- Per-slot maximum is an estimate (board maximum / slots). Firmware data can be wrong; soldered RAM may show as a slot.
- Under WSL or a VM the data describes the virtual machine, not the laptop.
- History is not trimmed for very long chats.

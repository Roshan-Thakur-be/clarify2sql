"""Interactive demo. Set GEMINI_API_KEY or ANTHROPIC_API_KEY before running.
Commands: /chat for general AI chat, /help for support, /wrong to report an answer, /quit to exit."""
import os
from sqlclarify import Engine
from sqlclarify import llm
from sqlclarify.support import SupportAgent
from sqlclarify.seed_db import create_demo_db

def ai_chat():
    history = []
    print("AI Chat: ask anything (type /back to return to SQL mode).")
    while True:
        message = input("chat> ").strip()
        if message == "/back":
            return
        if not message:
            continue
        reply, history = llm.chat(message, history)
        print("AI:", reply)

def support_chat(sup):
    print("Support: Hi! How can I help? (type /back to return)")
    while (m := input("you> ").strip()) != "/back":
        if m: print("Support:", sup.chat(m))

def main():
    if not os.path.exists("demo.db"): create_demo_db("demo.db")
    llm_provider = llm.provider()
    key_name = "GEMINI_API_KEY" if llm_provider == "gemini" else "ANTHROPIC_API_KEY"
    llm_on = bool(os.environ.get(key_name))
    eng = Engine("demo.db", use_llm=llm_on)
    sup = SupportAgent() if llm_on else None
    if not llm_on: print(f"[no {key_name}: only the rule-based clarifier will run]")
    print("Ask about the data, or type /chat for general AI chat. /help for support, /quit to exit.\n",
          eng.schema, "\n")
    while (q := input("> ").strip()) != "/quit":
        if q == "/chat" and llm_on:
            ai_chat()
            continue
        if q == "/chat":
            print(f"AI chat requires {key_name}.")
            continue
        if q == "/help" and sup: support_chat(sup); continue
        if q == "/wrong" and sup:
            print("Support:", sup.chat("The last answer was wrong.")); support_chat(sup); continue
        if not q: continue
        answered = {}
        while True:
            r = eng.ask(q, answered)
            if r.status != "needs_clarification": break
            for c in r.clarifications:
                print(f"? {c.question}")
                for i, o in enumerate(c.options, 1): print(f"   {i}. {o}")
                a = input("  choose number or type answer: ").strip()
                answered[c.term] = c.options[int(a)-1] if a.isdigit() and c.options else a
        if sup: sup.set_context(q, r.sql, r.message if r.status == "error" else "")
        if r.status == "ok":
            print("SQL:", r.sql)
            if r.reasoning: print("Why:", r.reasoning)
            print(r.columns)
            for row in r.rows[:20]: print(row)
        else: print("Error:", r.message, "(type /help if you need support)")

if __name__ == "__main__": main()

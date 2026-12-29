"""Pictures: keep them for follow-up questions, and describe them for models that can't see."""
import re

KEPT = {}  # chat id -> [images, follow-up messages left]. Memory only, never saved.


def keep(chat, images):
    """Return the images to send now: new ones, or the last ones for 3 more messages."""
    if images:
        KEPT[chat] = [images, 3]
        return images
    last = KEPT.get(chat)
    if last and last[1] > 0:
        last[1] -= 1
        return last[0]
    return []


def describe(call, images):
    """Describe images with a free vision model running in Ollama, such as moondream (Apache 2.0)."""
    base = "http://localhost:11434"
    try:
        names = [m["name"] for m in call("Ollama", "", "/api/tags", None, base)["models"]]
        model = next(n for n in names if re.search(r"moondream|llava|vision|vl\b|vl[:\d]|gemma3", n))
    except Exception:
        raise ValueError("this model can't read images. Pick a Gemini model, or install Ollama and run: ollama pull moondream")
    notes = []
    for number, url in enumerate(images, 1):
        out = call("Ollama", "", "/api/chat", {"model": model, "stream": False, "messages": [{
            "role": "user", "content": "Describe this screenshot and copy out any text in it.",
            "images": [url.split(",", 1)[1]]}]}, base)
        notes.append(f"Image {number}: {out['message']['content']}")
    return "\n\n[The app described the attached images, as you can't see them. It may contain mistakes.]\n" + "\n".join(notes)

"""Two AIs talking: one writes, the other reviews, the writer fixes."""
import re

REVIEW = ("Another AI answered the user's request below. Review its answer against the request and the project: "
          "look for bugs, wrong Roblox paths, missing parts and anything that was not asked for. "
          "Reply with exactly APPROVED if it is good. Otherwise list the problems briefly. Do not send code.")
FIX = ("A second AI reviewed your answer:\n{}\nFix what it got right, and say briefly if you disagree with a point. "
       "Then send your whole answer again, with every changed file in full.")


def words(reply):
    """The reply without its code blocks."""
    return re.sub(r"```.*?(```|$)", "[code]", reply, flags=re.S).strip()


def discuss(write, review, request, turn, reply, stopped, rounds=2):
    """write/review take a message list and return (text, cut off). Returns (final reply, talk)."""
    talk = []
    try:
        for _ in range(rounds):
            if stopped():
                break
            notes, cut = review([{"role": "user", "content": f"{REVIEW}\n\nREQUEST:\n{request}\n\nANSWER:\n{reply}"}])
            notes = words(notes)
            if cut or not notes:
                talk.append(["Reviewer", "(no usable review)"])
                break
            talk.append(["Reviewer", notes])
            if notes.upper().startswith("APPROVED") or stopped():
                break
            new, cut = write(turn + [{"role": "assistant", "content": reply}, {"role": "user", "content": FIX.format(notes)}])
            if cut or not new or ("```" in reply and "```" not in new):  # never lose working code
                talk.append(["Writer", words(new) or "(reply cut off)"])
                break
            reply = new
            talk.append(["Writer", words(new)])
    except ValueError as error:  # for example a free limit: keep what we have
        talk.append(["App", f"The AI talk stopped early: {error}"])
    return reply, talk

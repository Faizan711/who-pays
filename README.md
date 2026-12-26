# Who Pays?

**Something broke, got stolen or went wrong. This agent finds out who owes you money.**

Tell it what happened, by voice or text. It checks your warranties, insurance policies and card
benefits, shows you the exact clause that covers you, works out the amount, writes the claim letter
and reminds you before the deadline.

Built for [Fly.io Hack-mas 2026](https://fly.io/hackmas/). Live page: https://who-pays-calrt.sprites.app

> All policies in this repository are fictional. The agent gives a reading of a document, not legal or
> financial advice. The provider always makes the final decision.

## Example

"I dropped my phone yesterday and the screen cracked. The repair is $290. I bought it on November 2."

| Document | Answer | Why |
|---|---|---|
| Harbor Rewards Card | **About $240 back** | Covers accidental damage for 120 days, less a $50 excess |
| Oakline Renters Policy | Not worth claiming | The $500 excess is more than the repair |
| Nimbus Phone Warranty | No | Page 4 excludes cracked screens |
| Skylark Travel Policy | No | Doesn't apply to this incident |

## The AI reads. Code decides.

A confident wrong answer about money is worse than no answer, so the model never makes the decision.

1. **Listen.** Deepgram turns a voice note into text. You can correct it before anything happens.
2. **Understand.** Gemini extracts the item, cause, dates and cost. Missing facts become questions.
3. **Search.** Pinecone finds the documents that matter. Each one is then read in full, so an
   exclusion on another page isn't missed.
4. **Read.** Gemini proposes which clause applies, and must quote it with its page number.
5. **Check.** [`engine.py`](whopays/engine.py) confirms that each quote is on that page and that each
   number appears in its quote. If not, the answer is "can't confirm".
6. **Calculate.** The same file works out dates, limits, excess and payout.
7. **Claim.** The letter is filled in from checked facts and quotes. It is saved to Box only after you approve it.
8. **Remind.** The Sprite wakes each morning and reminds you 14, 7, 3, 1 and 0 days before the deadline.

**Try to trick it:** the page has a drill that assumes the model was fooled. It sends forged clauses and
altered numbers through the same checks and shows each one being blocked.

## How it uses Sprites

| Feature | Use |
|---|---|
| Connectors | Deepgram, Gemini, Pinecone and Box are called through the gateway. No API keys are on the Sprite or in this code |
| Persistent disk | Uploaded documents, claims and voice reminders survive sleep |
| Sleep and wake | The page costs almost nothing while idle and wakes when someone visits |
| Automations | A daily job wakes the Sprite to check deadlines |
| Network policy | The Sprite that opens PDFs can't connect to anything |
| Ephemeral disk and forks | That Sprite's disk is rebuilt from a clean copy after every PDF |
| Service grants | The main Sprite may send it a file and stop it, and nothing else |

## Opening PDFs safely

A PDF from a stranger could exploit the software that reads it. The connectors keep API keys safe, but
code running on the main Sprite could still *use* them. So the main Sprite never opens a PDF:

```
 who-pays (connectors)                 pdf-room (no connectors, no internet)
 ---------------------                 -------------------------------------
 upload ---------- PDF --------------> extract the text, with time and memory limits
 check the reply <- page text --------
 stop it --------------------------->  disk thrown away, rebuilt clean for the next PDF
```

If `pdf-room` can't be reached or wiped, the PDF isn't opened. There is no fallback. The text that
comes back is still untrusted, which is why every quote and number is checked afterwards.

**Credit:** the idea of opening documents on a separate, sealed Sprite and resetting it each time comes
from [Airlock](https://github.com/FilippoGalli001/airlock) by Filippo Galli, which won Fly.io's
Hacksgiving 2026. The code here is our own, and it resets by a cold stop of an ephemeral disk instead of
a checkpoint restore.

## Privacy and safety

- Each visitor gets a random cookie. Documents and claims are visible only to that visitor.
- PDFs are opened only on the sealed Sprite described above.
- Uploaded text goes to Pinecone and to Gemini's free tier, which may use it to improve Google's
  products. Don't upload private documents to the demo.
- Nothing is ever sent to an insurer or card company.

## Run it yourself

You need a Fly.io account and accounts with Box, Deepgram, Google AI Studio and Pinecone.

1. Create a Sprite: `fly sprites create who-pays --skip-console`
2. In the Fly dashboard, open **Sprites > Connectors**. Add Box, Deepgram, Google Gemini and Pinecone,
   and limit each one to the name prefix `who-pays`.
3. Copy the code with `sh deploy.sh`.
4. Set it up on the Sprite with `fly sprites console -s who-pays`:

   ```sh
   cd ~/who-pays
   python3 -m venv ~/venv
   ~/venv/bin/pip install -r requirements.txt
   ~/venv/bin/python -m whopays index
   ```

5. From your own machine, build the sealed PDF Sprite with `sh setup-pdf-room.sh`. Then start the page
   and the daily reminder:

   ```sh
   fly sprites services register who-pays web --port 8080 --cwd /home/sprite/who-pays \
     -- /home/sprite/venv/bin/python -m whopays.web
   fly sprites automations create who-pays deadlines --cron '0 9 * * *' --timezone Asia/Kolkata \
     --exec --after sleep_if_woken --timeout 5m \
     -- /bin/sh -c 'cd /home/sprite/who-pays && /home/sprite/venv/bin/python -m whopays.remind'
   ```

To try an upload, use `samples/Pinecrest Gadget Protection Plan.pdf`.

**Tests:** `python -m unittest`. They need no accounts or network. The only dependency is `pypdf`.

## Known limits

- Scanned PDFs aren't supported.
- The checks prove that a quote and its numbers are real. They can't prove that the model chose the right
  clause or noticed every exclusion, so the page shows the evidence and says "likely".
- Reminders appear on the page and in Box. For phone alerts, add the calendar file.

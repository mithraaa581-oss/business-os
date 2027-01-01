# Demo script (about 5 minutes)

The story: Nexora Retail sells homeware. Sales have dropped, a supplier is late with the best seller,
customers owe money and complaints are rising. BUSINESS OS finds it, links it and prepares the next
steps. A person decides.

## Before you start

1. Start the backend and frontend (see README) and check the AI connection with `scripts\check_ai.py`.
2. Open http://localhost:5173 signed out, so the welcome page shows **Explore Business OS**.
3. Rehearse once in full. The AI words its answers differently each time and can be slow or busy, so keep a
   finished question open in another tab, and a recording.
4. Every click on the demo button makes a new copy, so mistakes in rehearsal don't matter.

## The demo

| Step | Show | Say |
| --- | --- | --- |
| 1 | **Welcome page**: click Explore Business OS | "Your business, one step ahead. This is a made-up shop, marked DEMO on every page." |
| 2 | **Overview**: the health score and its line | "It was in the nineties in autumn and is about 70 now. It's calculated from records, not guessed by AI." |
| 3 | **Needs attention**: open three warnings (late supplier, late payment, falling sales) | "Each one shows its evidence, since when, and what to do." |
| 4 | **What problem are you facing today?**: click "My supplier is late and customers are complaining", then **Put the agents to work** | "I just describe the problem. BIZIQ picks the agents, they check the records and prepare the solution." |
| 5 | While it works: **Agent collaboration**, start Late payments and falling sales, then Replay step by step | "These are real tasks. They finish in under a second, so I'm replaying the recorded run slowly." |
| 6 | Back to **BIZIQ**: the plan, the answer and what is ready for a decision | "What it found, the evidence, and the work it has already put on my Approvals page." |
| 7 | **Approvals** | "Agents prepare work. They can't approve or send anything, and the code enforces that." |
| 8 | Read the expected impact, edit a word, **Approve** | "I decide, and I send it myself." |
| 8b | Mark it as sent, then **Overview**, *What it has led to* | "The website counts its own impact from records: money chased, suppliers asked, customers answered." |
| 9 | **Audit history** | "Who did what is recorded. The database refuses edits, and this checks that no entry was changed." |
| 10 | **What-if simulator**: Sales fall 20% | "What if it gets worse? This is hypothetical, and no record changes." |
| 11 | Keep it, then add Supplier prices rise 10% | "Now I can compare them before I choose." |
| 12 | **Analytics**, then **Weekly report** | "And one page to print or save for a meeting." |

Extra, if there is time: from the Overview, **Write it in Gmail** and send a problem. Keep the Overview open: it shows the agents at work when the email arrives. Then
show the reply in the inbox. Keep a recording in case the internet is slow. Or, on the Overview, **Add a photo** of a supplier's note. BIZIQ writes what it sees in the box. Check the
numbers aloud: "The AI can misread, so a person checks first." Or **Workflows**, New workflow, and describe one in a sentence. BIZIQ fills in the steps
and nothing is saved until you save it. Or run **Risk & Fraud**, Find duplicate bills.

## How it meets the criteria

These are common criteria. Replace them with your competition's own.

| Criterion | Evidence |
| --- | --- |
| Innovation and creativity | AI chooses and explains, code calculates, people approve. Rejections guide later investigations. |
| AI agent functionality | BIZIQ gives tasks to nine agents over several rounds. Agents also ask each other. |
| Autonomy and decision-making | Autopilot starts by itself on new or worsening warnings and records decisions with reasons. |
| Technical implementation | Database-level tenant separation, role permissions, a tamper-evident audit history, two AI providers and automated tests on real PostgreSQL. |
| Real-world impact | From a typed problem to a message ready to send. Money chased, late suppliers asked, orders, replies and acceptance rate are counted from records. See PILOT.md for trying it with a shop owner. |

## Questions to expect

- **Are the nine agents AI?** The agents are rule-based specialists. The AI is the coordinator that
  decides which to use, reads their results and chooses what to do.
- **What if the AI is wrong?** It can only submit what an agent prepared from records, and a person decides.
- **Is the simulator a prediction?** No. It is arithmetic on an average month, with its assumptions listed.
- **Does it send emails or orders?** Yes, by email, but only after a person approves a message and then chooses to send it. In
  the demo, email goes only to a test address. Agents and Autopilot can't send anything
  to customers or suppliers. If problems by email are set up, BIZIQ answers the person who wrote by itself.
- **What does it cost to run?** Checks are free rules. The AI runs when someone asks, or when Autopilot sees
  something new or worse, at most 6 times in 24 hours by itself.
- **Is this real customer data?** No. The company and its records are made up.

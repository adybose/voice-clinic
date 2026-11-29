# Kickoff prompt for Claude Code

Paste the text below into `claude`, started in the repo root.

---

You are building the Voice Clinic prototype in this repository. Read `CLAUDE.md`, `specs/requirements.md`, `specs/design.md` (its "Implementation decisions" section overrides older text) and `specs/tasks.md` before writing any code. Use the skills in `.claude/skills/` when you work on the interpreter (`pipecat-interpreter`), the phone agent (`dograh-agents`) and the AI calls (`sarvam-gemini`). The `dograh` MCP server is connected for building and inspecting Dograh agents.

Work through `specs/tasks.md` in order, starting at M1. For each task:
1. Say in two or three lines what you will do and which requirement IDs it covers.
2. Implement it with tests. Check library APIs against the installed versions or the official docs before relying on them.
3. Run the task's Check. Fix failures before moving on.
4. Tick the task in `specs/tasks.md`, record any design deviation under "Implementation decisions" in `specs/design.md`, and commit with a conventional message and no Claude attribution lines.

Stop and ask me whenever a task is marked `[HUMAN]`, when you need a new setting in `.env` (add it to `.env.example` and tell me), or when a requirement is ambiguous. Never read `.env`. After each milestone, give me a short summary: what works, how to try it, and the measured latencies where relevant.

Start with M1.

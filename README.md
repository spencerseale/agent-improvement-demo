# Braintrust workshop

A hands-on intro to Braintrust in a [marimo](https://marimo.io) notebook. You trace a small
agent, find an issue with Patterns, and fix it with evals.

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, and the
[GitHub CLI](https://cli.github.com) (`gh`) for the last section. Clone this repo and run
everything below from the repo folder:

```bash
git clone https://github.com/spencerseale/agent-improvement-demo.git
cd agent-improvement-demo
```

## 1. Install the Braintrust CLI

```bash
curl -fsSL https://bt.dev/cli/install.sh | bash
bt --version
```

If `bt --version` says `command not found`, open a new terminal.

## 2. Log in

```bash
bt login --oauth
```

## 3. Add your API key

```bash
cp .env.example .env
```

Open `.env` and paste your key after `BRAINTRUST_API_KEY=`. Create a key in Braintrust under
**Settings → API keys**.

```
BRAINTRUST_API_KEY=sk-...
```

## 4. Set your name

At the top of `workshop.py`, change `PARTICIPANT` to your name (e.g. `"jdoe"`). Your traces go
to the project `bt-workshop-<your-name>`.

## 5. Start the notebook

```bash
uv sync
uv run marimo edit --watch workshop.py
```

The notebook opens in your browser. Follow it from the top.

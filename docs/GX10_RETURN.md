# GX10 return checklist

The GX10 goes back to the hardware desk by **3:45 PM Sunday**, in the condition it came in. Start this at 3:15. Run the commands from the laptop unless a step says otherwise. `GX=asus@169.233.72.176`.

Nothing here deletes anything. Where a step says "move aside", it means `mv` into `~/_to_delete/` on the GX10; a person decides later what really goes.

The facts on this page were read from the GX10 on Oct 11 between 5:42 and 6:19 AM and again at 8:43 and 10:27 AM, with commands that only read. Sessions and folders were still being added then. So each step first lists what is there, and you act on that list, not on this page.

## 1. Nothing is running

```bash
ssh $GX 'curl -s 127.0.0.1:8080/status; echo; tmux ls; ps -u asus -o pid,etime,cmd | grep -E "run_eval|review_batch|e1.py" | grep -v grep'
```

Expect `"live_run":null,"review":null` and no eval line. If something is still running, let it finish or note it; don't kill a run whose rows we still want. At 6:18 AM an experiment was still running in tmux `e4`.

## 2. Nothing is stranded on the GX10

The GX10 can't push, so anything committed or changed only there is lost when it goes back. This looks at every checkout in the home folder:

```bash
ssh $GX 'for d in ~/caliper* ~/cal-* ~/ap-* ~/byo-*; do [ -e "$d/.git" ] || continue; echo "== $d ($(git -C "$d" rev-parse --abbrev-ref HEAD))"; git -C "$d" status --short | head -20; git -C "$d" log --oneline HEAD --branches --not --remotes | head; done'
```

- A line with a commit hash is a commit that this checkout sees on no remote branch. On the laptop, run `git fetch` and then `git branch -r --contains <hash>`. If it names a branch, the commit is safe on GitHub.
- Lines that start with `??` or ` M` are files that are new or changed only there. If they are results, copy them to the laptop (step 3) and commit them there.

At 8:43 AM there were 19 checkouts, on `main`, `experiments`, `e5-cadprompt`, `vercel-live`, `voice`, `byo-cad`, `ux-flows` and `deploy-ux`. The result folders that once lived only on the GX10 (`eval/results_e4/` in `~/caliper-e4`, `eval/results_e5/` in `~/caliper-e5h`) are on `main` now. `~/caliper-e4` and `~/caliper-e5` still list commits of their own: they are the `experiments` branch as it was copied there, and `main` has them.

## 3. Final export

On niss's Windows laptop, from the repo root (the dry run prints sizes and copies nothing):

```powershell
powershell -ExecutionPolicy Bypass -File scripts/export_tonight.ps1 -DryRun
powershell -ExecutionPolicy Bypass -File scripts/export_tonight.ps1
```

That script takes the folders of Saturday night only. It does not take the checkouts added on Sunday (`~/caliper-l5`, `~/caliper-e4`, `~/caliper-e5h` and others), `~/caliper-api/export` or the logs. Copy those with `scp -r` from the list the first command below prints.

On a Mac or Linux laptop, this takes every result, artifact and export folder of every checkout (139 MB in all at 6:18 AM), then the databases, logs and run scripts:

```bash
mkdir -p export/final && cd export/final
ssh $GX 'cd ~ && ls -d caliper*/eval/results* cal-*/eval/results* ap-*/eval/results* caliper*/artifacts cal-*/artifacts ap-*/artifacts caliper*/export 2>/dev/null' > folders.txt
for d in $(cat folders.txt); do mkdir -p "$d" && rsync -a "$GX:$d/" "$d/"; done
for d in $(ssh $GX 'cd ~ && ls caliper*/caliper.db'); do mkdir -p "$(dirname "$d")" && rsync -a "$GX:$d" "$d"; done
rsync -a "$GX:*.log" "$GX:caliper_hwcheck.txt" "$GX:l5_run.sh" "$GX:ea_deploy_api.sh" .
```

`export/` is gitignored. Check the copy opened: `ls export/final/caliper-api/artifacts/runs | wc -l` should match `ssh $GX 'ls ~/caliper-api/artifacts/runs | wc -l'`.

## 4. Stop the tunnel, then our tmux sessions

**The tunnel.** tmux `tunnel` (started by `bash scripts/tunnel.sh start`) gives the API a public address for https://caliper-olive.vercel.app. It must be off when the GX10 goes back. Stop it first, so the public address stops working, and check that it is gone:

```bash
ssh $GX 'bash ~/caliper-api/scripts/tunnel.sh stop'
ssh $GX 'for p in cloudflared ngrok autossh; do pgrep -x $p >/dev/null && echo "$p IS STILL RUNNING" || echo "$p: not running"; done'
```

Expect `PASS  the tunnel is off` and three "not running" lines. If one is still running, find its session with the list below and stop that session too. The Vercel site keeps working: with no GX10 to answer, it plays the recorded run.

**The updater.** `scripts/auto_update.sh` pulls `main` into `~/caliper-api` and restarts `api`, but only in tmux `updater` and only while `.env` says `AUTO_UPDATE=1`. Stop it and switch it off:

```bash
ssh $GX 'tmux kill-session -t updater 2>/dev/null; sed -i "s/^AUTO_UPDATE=.*/AUTO_UPDATE=0/" ~/caliper-api/.env; grep AUTO_UPDATE ~/caliper-api/.env'
```

Expect `AUTO_UPDATE=0`. The GX10 has no crontab either: `ssh $GX 'crontab -l; pgrep -af "[e]a_deploy|[a]uto_update"'` should print only "no crontab for asus".

**Our tmux sessions.** List them with what each one runs, then stop ours:

```bash
ssh $GX 'tmux ls; tmux list-panes -a -F "#{session_name}: #{pane_start_command}" | cut -c1-160'
ssh $GX 'bash ~/caliper-api/scripts/kiosk.sh stop; for s in tunnel updater api-vtest api byoapi byoapi2 uxapi1 uxapi2 vtest-lock fin e4 e5 e5h l5 evals eval r1v3 v4 r1qwen replay8090; do tmux kill-session -t "=$s" 2>/dev/null; done; tmux ls'
```

At 10:27 AM the sessions were `api`, `qwen` and `tunnel`, and the kiosk's Firefox was open behind the desktop's lock screen. At 8:43 AM there were also the test sessions `byoapi`, `byoapi2`, `uxapi1`, `uxapi2` and `vtest-lock` (`fin` appears while a test run is going). Earlier that morning there were also `api-vtest`, `e4`, `e5`, `e5h` and `l5`; the other names in the command are from Saturday night. Expect only `qwen` left (see step 7). A session that is not in the command was started after this was written: read what it runs in the first command's output, and stop it if it is ours.

## 5. Log out of every account

Checked on Oct 11 at 6:18 AM and again at 8:43 AM: `gh` is not installed, and there is no `~/.git-credentials`, no `~/.config/gh`, no global git config, no Hugging Face token, no `~/.claude`, no `~/.netrc`, no `~/.vercel`, no `~/.config/ngrok` and no `~/.cloudflared`. `~/.npmrc` holds one `prefix` line and no token. Check again, because a lot can happen after that:

```bash
ssh $GX 'gh auth status 2>&1 | head -3; git config --global --list; ls -la ~/.git-credentials ~/.config/gh ~/.cache/huggingface/token ~/.claude ~/.netrc ~/.vercel ~/.config/ngrok ~/.cloudflared 2>&1; tailscale status | head -1'
```

- **GitHub CLI or git credentials found:** `gh auth logout`, and move `~/.git-credentials` aside.
- **ngrok.** It is installed (`~/bin/ngrok`), with no config file at 6:18 AM, so no authtoken was stored. If `~/.config/ngrok/ngrok.yml` exists now, look for the token line with `ngrok config check` and `grep -c authtoken ~/.config/ngrok/ngrok.yml` (it prints a count, not the token). Then reset the authtoken in the ngrok account from your own laptop, so the stored one stops working, and move the file aside.
- **cloudflared.** The tunnel in step 4 is a quick tunnel, which needs no account. If `~/.cloudflared` exists now, someone logged in: move it aside.
- **tailscale.** It was on the box before us (installed in March) and says "Logged out." Leave it. If it shows a login, the person who logged in runs `tailscale logout`.
- **`.env` files hold keys now.** List the names in each one, without their values:

  ```bash
  ssh $GX 'for f in ~/caliper*/.env ~/cal-*/.env ~/ap-*/.env ~/byo-*/.env; do [ -f "$f" ] && echo "$f: $(grep -oE "^[A-Za-z_][A-Za-z0-9_]*" "$f" | tr "\n" " ")"; done'
  ```

  The one that matters is `~/caliper-api/.env`. What it held, as read at these times: at 8:43 AM a phone number (`CALIPER_NOTIFY_PHONE`), next to `RESULTS_DIR`, `CORS_ORIGINS` and `AUTO_UPDATE`; at 9:45 AM `CALIPER_LLM_TOKEN` and no ElevenLabs or Twilio key. The public demo once had a passcode in this file; it was switched off at 9:17 AM and there is none now.

  Names to look for, values never printed:

  - `CALIPER_LLM_TOKEN`: the secret for the `/llm/` door, made by `python scripts/voice_agent.py token`. It is also saved as an ElevenLabs workspace secret.
  - What `bash scripts/voice_env.sh` writes when someone switches voice on: `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, `ELEVENLABS_AGENT_ID`, `ELEVENLABS_PHONE_NUMBER_ID`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` and `CALIPER_NOTIFY_PHONE`.

  Move aside every `.env` that holds a key, a token or a phone number, and tell the person who decides what goes: a moved file is still on the disk. Moving a file does not cancel a key. Any ElevenLabs or Twilio key that was on the box is reset in that account from a laptop, and so is the workspace secret that holds `CALIPER_LLM_TOKEN`.
- **SSH keys.** `~/.ssh/authorized_keys` had 2 keys, and both were our laptops' keys (the comment at the end of each line names the laptop). Do this last, because after it ssh from that laptop stops working: copy the file into `~/_to_delete/` first, then take out our lines. Leave any key that was there before us.
- **The browser on the GX10's own desktop** (do this at its keyboard). Only Firefox is installed. Its profile in use, `~/snap/firefox/common/.mozilla/firefox/205cik0d.default-1791671222892`, was made on Oct 10 at 3:27 PM, so everything in it is ours, and it has cookies and saved logins. Sign out of GitHub, Google, Devpost and Discord, then clear history, cookies and saved logins. The kiosk uses profiles of its own: if `~/snap/firefox/common/caliper-kiosk` or `~/.cache/caliper-kiosk-chromium` exists, move it aside (the Firefox one exists since 10:20 AM, when the kiosk was opened; the Chromium one did not exist at 10:27 AM).
- **Claude Code or other tools signed in on the box:** if `~/.claude` exists, run `claude` there and `/logout`.

## 6. Our files (human decision)

Ours, all made on Oct 10 or 11:

```bash
ssh $GX 'ls -d --time-style=long-iso -l ~/caliper* ~/cal-* ~/ap-* ~/ap_* ~/byo-* ~/bin ~/l5_run.sh ~/ea_deploy_api.* ~/ux.held.log ~/qwen.lock ~/llama-server.log ~/_to_delete /tmp/caliper* /tmp/e4* /tmp/e5* 2>/dev/null'
```

That is every `~/caliper*`, `~/cal-*`, `~/ap-*` and `~/byo-*` folder and log (the checkouts and test copies, `~/caliper-venv`, `~/caliper-e5-data`, `~/caliper-voice-setup`, `~/caliper_hwcheck.txt`), the `~/ap_*` scripts and logs, `~/bin` (ngrok and cloudflared), `~/l5_run.sh`, `~/ea_deploy_api.sh` and its log, `~/ux.held.log`, `~/qwen.lock`, `~/llama-server.log`, `~/_to_delete` (it also holds older UI builds, in `ui_dist_old`), and our files in `/tmp`.

Not ours:

- the Ollama models (`gemma4`, `nemotron-3-super`, `nemotron3`, `qwen3.6`, all dated months before the event) and `~/run_*.sh` (dated May 11);
- `~/llama.cpp`, `~/unsloth` and `~/venv`. They are dated May 10, five months before the event. We only used them: llama-server and the Qwen model files come from there. Don't move them;
- `tailscale`, and Firefox's older profile `xuz52dz5.default` (made in May).

Ask the hardware desk whether they want our folders left or removed. If removed, move them into `~/_to_delete` and tell the desk; don't `rm -rf` anything at 3:40 PM.

## 7. llama-server (human decision)

`tmux qwen` (llama-server on 127.0.0.1:8001) was started by us on Saturday at 16:58. Before that, the models sat in Ollama. Leave it as it is until a person decides with the desk whether it keeps running or stops:

```bash
ssh $GX 'tmux kill-session -t qwen; sleep 2; nvidia-smi | head -15'
```

Don't stop it before the 2:00 PM judging is over, and not before step 1 shows nothing running.

## 8. Before walking away

- [ ] Step 3's copy is on a laptop and opens.
- [ ] `git status` on the laptop is clean and pushed.
- [ ] Step 4 shows no tunnel, and `tmux ls` shows only `qwen` (or nothing, after step 7).
- [ ] Replay works on a laptop for the 4:00 PM finals: `REPLAY=true` in the laptop's `.env`, `npm run build` in `ui/`, `python -m uvicorn api.main:app --port 8080`. This is untested on a laptop without CadQuery beyond `api.main` importing.
- [ ] ASUS survey done.
- [ ] GX10, power brick and cables back at the desk by 3:45 PM.

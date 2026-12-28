# 0028 Another Docker in WSL can cut Rem Foundry's containers off

Status: accepted, M3 step 8 (2026-12-28). Default (option A) approved by the product owner.

**What happened.** In the M3 package test, all WSL distributions shared one network (WSL's default
NAT mode). When the dev Ubuntu restarted and its Docker started, Docker rewrote the shared firewall
rules: the rules for Rem Foundry's container networks were gone, the web container could no longer
reach the API, and the app stopped answering until Rem Foundry's Docker restarted. It happened twice.
A PC that runs only Rem Foundry is not affected.

**Decision (option A).**
- Now: the install notes say that no other WSL distribution with Docker should run on the PC.
- M4: Rem Foundry checks every minute that its own containers reach each other (web → API → database).
  If they cannot, it restarts its Docker, which writes its rules again, and records it in the
  system log. Runs continue from where they stopped (DBOS, tested in step 8 with the worker killed).

**Not chosen (option B).** WSL's "mirrored" network mode changes how the whole PC's WSL works and
needs its own trial on test PCs. Revisit if option A is not enough.

**Not checked.** Docker Desktop (it runs its own WSL distribution); WSL's mirrored mode.

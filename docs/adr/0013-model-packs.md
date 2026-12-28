# 0013: Signed model packs

**Status:** accepted, 2026-12-28.

**Decision.** The app installs only model packs from a list that is signed with one key.
- **The owner of the project holds the private key,** outside the repository, protected by a passphrase and with a backup. The app contains
  only the public key.
- **Packs come from a test server on the developer's computer** until publishing the weights is approved. Debug builds know its address and a test
  key. Release builds have neither, and say that there are no models yet.

**How it works**
- `catalog.txt` has the signature (ECDSA P-256, SHA-256) on its first line and the list after it. The app checks the signature over the exact bytes before
  it reads any of them.
- The list has a number that only goes up. The app refuses a lower one, so nobody can bring back an old list with a known mistake.
- Each file is named by its SHA-256 and checked against it after loading. So it does not matter who runs the server or the network.
- A `.cortexpack` file is the same list and files in one uncompressed zip, for phones without a network.
- Downloads use Android's own HTTP client. An extra library would only add size.

**What it costs**
- **If the key is lost, installed apps cannot get new packs** until they get an app update with a new public key.
- If the key is stolen, the thief can send models to phones whose download address or files they also control. Only an app update ends that.
- Somebody who controls the server can hide a new list. The app does not notice, because it has no date to compare with.

**Revisit if** packs come from more than one source, or the key has to change.

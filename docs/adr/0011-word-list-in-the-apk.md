# 0011: The app contains the word list, but no model weights

**Status:** accepted, 2026-12-27

**Decision.** The APK holds the word list that both Core models use, as a file without weights. Every document is split
into chunks with it, whether Core is installed or not. [0003](0003-models-outside-the-apk.md) stays: no weights in the APK.

**Why.** Chunk sizes are counted in the model's word pieces. Without the list, an app without Core would have to split documents by
another rule, and split them all again when Core is installed. Chunk numbers and citations would then change under the user.

**Consequences**
- Installing Core only adds vectors. Text, chunks and keyword index stay as they are.
- The app grows by the size of the list. It counts towards the 20 MB limit.
- **The list and the pack must match.** The pack catalog names the list it was made with. A search model with another list needs
  an app update, and then every document is split again.
- The search model's file keeps its own copy of the list for now. Removing it would make Core about 1.8 MB smaller, but then a pack
  file could not be used without the app.

**Revisit if** a multilingual pack arrives, because it will need another list.

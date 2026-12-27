MY CLIPPER 7

Start
  1. Unzip into a new folder.
  2. Double-click setup.bat once. It installs or updates everything.
  3. Open My Clipper from your desktop, or with app.bat.

New in 7.4
  Optional Groq backup for captions, in Settings. Each person adds their own free key.
  The key is kept in %LocalAppData%\MyClipper\groq_key.txt. Never share that file.

New in 7.3
  Captions check themselves. Where speech recognition got stuck or skipped talking, the app
  listens again with a second model, then a third. Parts that stay unclear are listed for you.

New in 7.2
  Captions no longer get stuck repeating one phrase, and never stack on top of each other.
  "Fix misheard words" corrects names and words in captions, for example Chad = chat.
  The opening text stays off the face, and clips start at the beginning of a sentence.
  Videos you already searched are listened to once more. Press find again for new moments.

License
  PolyForm Shield 1.0.0. Free to use, also for your own channels. Not for sale or as a paid service. See LICENSE.txt.

Make a setup.exe to share
  Double-click build-installer.bat once. It installs the free Inno Setup tool, then makes
  dist\My-Clipper-Setup.exe. Share that file. It installs My Clipper and everything it needs.

API for scripts and other programs
  Double-click api.bat, then read API.md. python example.py <link or file> shows it working.

Your name and a donation link
  Open about.json in Notepad. Put your donation page in "donate" (it must start with https://).
  The Support button appears in the app once a link is there. Leave it empty to hide it.

Where things are
  Downloads and clips   Videos\My Clipper
  Models and settings   %LocalAppData%\MyClipper   (shared by later versions)
  Log                   %LocalAppData%\MyClipper\clipper.log

If the window does not open, run debug.bat and send the text it shows.
Only download and post videos you have the right to use.

MY CLIPPER 7

Start
  1. Unzip into a new folder.
  2. Double-click setup.bat once. It installs or updates everything.
  3. Open My Clipper from your desktop, or with app.bat.

License
  Open polyformproject.org, find the PolyForm Shield License 1.0.0 and copy its text.
  Paste it under the notice in LICENSE-template.txt and save the file as LICENSE.txt.
  The installer shows it and installs it automatically.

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

CLIPWICH 9

Install or update
  1. Unzip this folder.
  2. Double-click "Make installer.bat". It gets the free Inno Setup tool once and makes Clipwich-Setup.exe.
  3. Close Clipwich, then run Clipwich-Setup.exe. Clips, settings and keys stay. You can share this file with others.

In this folder
  Make installer.bat    makes Clipwich-Setup.exe
  app                   the program
  extra                 repair, error window, API for your own scripts, licences
  installer             how the setup file is built

New in 9.0
  Music: choose the track, volume, where it plays and where the song starts. Works before export and on finished clips.
  Redo captions puts the new clip in the place of the old one. No copies are kept.
  Settings shows what takes up space, and deletes old copies, leftovers and streams.
  Titles, descriptions and hashtags without swearing. A bigger AI at Groq can write them, with your own free key.
  Analysis updates by itself: viewers every 20 seconds, clip views every 5 minutes, your own views about every 3 minutes.
  More movement in the window. Turn it off in Settings.
  The installed folder has three parts now: app, runtime (Python) and extra.

If something doesn't work
  Open the installed folder: %LocalAppData%\Programs\Clipwich\extra
    Repair.bat          installs everything that Clipwich needs again
    Show errors.bat     opens Clipwich with a window that shows errors

Where things are
  Downloads and clips   Videos\My Clipper
  Your own music        Videos\My Clipper\Music   (only music you may use)
  Models and settings   %LocalAppData%\MyClipper   (the old name stays, so nothing has to be downloaded again)
  Log                   %LocalAppData%\MyClipper\clipper.log

Your name and a donation link
  Open app\about.json in Notepad. The donation page must start with https://. Leave it empty to hide the Support button.

License
  PolyForm Shield 1.0.0. Free to use, also for your own channels. Not for sale or as a paid service. See LICENSE.txt.
  Only download and post videos you have the right to use.

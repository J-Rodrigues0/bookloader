# Design

## Context

See `proposal.md` for the motivation. What shapes the approach, with how it was checked on 2026-12-31:

- **The page has to write the file.** The Kobo is connected to the user's computer, not to the Pi. The browser's [folder picker](https://developer.mozilla.org/en-US/docs/Web/API/Window/showDirectoryPicker) is the only way for a page to write to it. It needs a click and HTTPS. Tried in Chromium 159: on plain HTTP under another host name, the function does not exist.
- **WebUSB is no way around the picker.** It [blocks storage devices](https://groups.google.com/a/chromium.org/g/blink-dev/c/LZXocaeCwDw), and also needs the user to pick the device first.
- **Brave turns the folder picker off.** It is [behind a flag](https://developer.chrome.com/docs/capabilities/web-apis/file-system-access), and João uses Brave. Brave's source still has [that flag](https://github.com/brave/brave-core/blob/master/browser/about_flags.cc), for desktop systems only.
- **Chrome on Android can do it, by its source.** It has the folder picker [since version 132](https://groups.google.com/a/chromium.org/g/blink-dev/c/x3IcFv2jY6c) and opens Android's own one. Android [allows the root of a USB drive](https://github.com/aosp-mirror/platform_frameworks_base/blob/master/packages/ExternalStorageProvider/src/com/android/externalstorage/ExternalStorageProvider.java) there and does not hide its `.kobo` folder. Phone makers can change this, and it was not tried on a phone. Brave has its setting only on computers.
- **Chrome refuses `/run`.** Its [list of blocked folders](https://github.com/chromium/chromium/blob/main/chrome/browser/file_system_access/chrome_file_system_access_permission_context.cc) has `/run` with everything below it. Another Kobo web app [reports the same](https://github.com/nicoverbruggen/kobalt/discussions/225) since Chrome's update of 11 November 2026. Brave is built on Chromium, but this was not tried in Brave.
- **The page cannot fetch the files from the sites.** None of the answers from Project Gutenberg, the Internet Archive and Wikisource had the header (`Access-Control-Allow-Origin`) that lets another site's page read them. Normal download links do not need it.
- **Project Gutenberg's website is [for people, not programs](https://www.gutenberg.org/policy/robot_access).** Its [mirror list](https://www.gutenberg.org/MIRRORS.ALL) names `gutenberg.pglaf.org`, run by Project Gutenberg, which includes the generated EPUB and MOBI files.
- The app uses only the standard library, and the Pi has 2 GB of memory.

## Goals / Non-Goals

**Goals:**

- No change for browsers that cannot do this.
- Steady, low memory use on the Pi, whatever the size of the book.
- As much logic as possible in Python, where the existing tests can reach it.

**Non-Goals:**

- A program or browser extension on the user's computer. It could notice any Kobo, but has to be installed and updated on each computer.

## Decisions

### Recognise the Kobo by its `.kobo` folder

Every Kobo has a `.kobo` folder at the root of its drive. The page keeps the picked folder in IndexedDB. While the page is visible, it checks every 3 seconds whether `.kobo` can be opened: that is what "connected" means. This finds both plugging in and unplugging, and rejects other folders.

After the browser is closed, Chrome asks for access again. With ["Allow on every visit"](https://developer.chrome.com/blog/persistent-permissions-for-the-file-system-access-api) it stops asking. Until then, one click on "Connect Kobo" is needed per visit, because a page may ask only after a click.

Alternative: the browser's events for changed folders. They are less certain for a drive that disappears, and one small check every 3 seconds costs nothing noticeable.

### Explain the setting in Brave

With the flag off, Brave looks like a browser without support. The page recognises Brave by `navigator.brave`, and shows the address of the setting instead of the "Connect Kobo" button. It shows the address as text to copy, because a page cannot link to `brave://`. It does so only on a computer and over HTTPS, where the setting helps.

Alternative: only mention it in the README. Then the page would show nothing, and the user could not tell why.

### Pass the files through the Pi

A new address, `/file?source=…&id=…&format=…`, gets the file from the site and passes it on in blocks of 64 KB, so the Pi never holds a whole book. The app builds the site's address itself from the source, the book and the format. It never takes an address from the request, so nobody can use the Pi to reach other servers.

- **Project Gutenberg:** the number, from the mirror `gutenberg.pglaf.org` instead of the website.
- **Internet Archive:** the existing `locate`.
- **Wikisource:** the page title, from the same export service as the download button.

Each request sends the app's user agent, and only a user's click starts one. When the site fails before the file starts, the answer is 502. When it fails halfway, the connection closes before the announced length, so the page sees an error. Files without a known length, as Wikisource can send, are sent in chunks for the same reason.

Alternative: ask the user to download the file and then pick it. It needs no relay, but is no faster than copying it by hand.

### Let the server prepare the button

`render_book` adds a hidden "Load to Kobo" button with the site, the book, the suitable formats, the selected format and the file name without extension. `kobo.js` shows the buttons while a Kobo is connected. File names and format choice are then plain Python with normal tests.

The name is `Title - Author (Site)`. The site keeps the same book from two sites apart. Characters that the Kobo's FAT32 drive does not allow become spaces, and dots and spaces at the ends are removed. The title is cut to 80 characters and the author to 40, which keeps the name under 150.

### Keep the script in `kobo.js`

The script is too long for the text in `app.py`. The app reads it at startup and puts it in the page, as it does with `style.css`. The dialog is a standard `<dialog>` element, which handles the keyboard and focus.

### Write with the browser's own safe save

The browser writes to a temporary file and gives it the final name only when the page closes it. On an error the page cancels the write, so no incomplete book appears under its name. The browser first creates an empty file, which the page removes on an error. It cannot do that when the Kobo is unplugged during the write, so it treats an empty file as missing on the next load. The page gets the whole file before it starts to write, which keeps that moment short. The page checks whether the file exists before it starts, to ask about replacing it.

## Risks / Trade-offs

- [The laptop opens USB drives in `/run/media`, so the browser refuses the Kobo] → When the picker fails, the page shows on Linux how to open the Kobo in `/media` instead. João chose to find out on the first try, so task 1.1 comes after the merge.
- [Brave could treat remembered access differently from Chrome, and might not offer "Allow on every visit"] → Task 1.1 checks it in Brave. Without it, one click on "Connect Kobo" is needed on each visit.
- [The remembered drive is not found after plugging in again, because it got another path] → "Connect Kobo" always lets the user pick again. Task 1.1 checks this too.
- [Large scans take long, because they pass through the Pi and possibly Tailscale] → The dialog shows the progress and can be cancelled.
- [On Android the browser copies the finished file to the Kobo, so unplugging during the copy can leave part of a book] → On other errors the page removes it. The dialog asks to eject the Kobo first.
- [Anyone who can open the app can use the Pi to get these books] → The same people can already search and download, and only the three sites are reachable.
- [The tests do not run JavaScript] → The Python tests cover the server side. The script is checked in Chromium, which Brave is built on, with a stand-in folder before merging, and with the real Kobo after it.

## Migration Plan

A normal merge to `main` installs it. Nothing is stored on the Pi, so going back to the previous version is enough to undo it. Books already on the Kobo stay there.

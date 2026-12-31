# Proposal

## Why

Getting a book from the app onto a Kobo takes three steps today: download it, find it in the downloads folder, and copy it to the reader. The page can do this in one step when the Kobo is connected to the computer that has the page open.

## What Changes

- A **Connect Kobo** button appears in browsers that can write to a USB drive. The first time, the user picks the Kobo's drive.
- After that, the page recognises the Kobo by itself while the page is open, and shows whether it is connected.
- While a Kobo is connected, each book that has a suitable format gets an extra **Load to Kobo** button, next to its download buttons.
- The button opens a dialog where the user selects the format: EPUB, PDF, MOBI or TXT, depending on the book. AZW3 is left out, because [Kobo does not list it](https://help.kobo.com/hc/en-us/articles/360017763713).
- The file is saved in a folder called `bookloader` at the root of the Kobo, which is created when it is missing.
- Files for the Kobo go through the Pi. Downloads with the existing buttons still go straight from the site to the browser.

### Differences from the request

- **The page cannot notice a Kobo it has never seen.** Browsers show a page no USB drives until the user picks one. So the user picks the Kobo once and chooses "Allow on every visit" when the browser offers it on a later visit. From then on the page recognises it without a click.
- **It works only in Brave, Chrome, Edge and similar browsers on a computer, and in Chrome on Android.** João asked for computers first and Android next. Firefox and Safari do not let a page write to a drive. They keep the download buttons.
- **Brave needs one setting first.** João uses Brave, which has this turned off. The user turns on "File System Access API" at `brave://flags/#file-system-access-api` and restarts Brave. The page says so when it is off. The setting lets every site ask for access to a folder, but each site still needs the user to pick one.
- **It works only over HTTPS**, such as the Tailscale address. At `http://PI:8081` the browser turns the feature off.
- **On some Linux systems the browser refuses the Kobo's drive.** Since November 2026, Chrome blocks everything under `/run`. Brave is built on the same code, so it is expected to do the same. Systems such as Arch and Fedora open USB drives in `/run/media`. Ubuntu and Debian use `/media`, which is not blocked. The page shows how to change the location.

### Out of scope

- Converting books to another format, including Kobo's own KEPUB.
- Listing or deleting books on the Kobo.
- Ejecting the Kobo, which a page cannot do. The page reminds the user to do it.
- iPhones and iPads, and Brave on Android, where a page cannot write to a drive.

## Capabilities

### New Capabilities

- `kobo-loading`: recognising a connected Kobo and loading a book onto it in a chosen format.

### Modified Capabilities

None. The project has no specs yet, and searching and downloading stay as they are.

## Impact

- `app.py`: the new button, the dialog and an address that passes a book's file on to the page.
- `sources.py`: each site gives the address of a file from the book's number or name.
- New `kobo.js`, and additions to `style.css`.
- `README.md`: the new feature, its requirements, and the change to "Files go from the site straight to your browser, not through the Pi".
- The Pi carries the files that go to a Kobo. Nothing is stored on it.
- No new packages, and no change to `deploy/`.
- It needs the HTTPS address of the app to work first.

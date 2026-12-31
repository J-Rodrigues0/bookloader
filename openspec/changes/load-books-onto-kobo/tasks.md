# Tasks

## 1. Check the two unknowns

- [ ] 1.1 After the merge, with João's Kobo and laptop: note where the system opens the drive (`findmnt | grep -i kobo`), turn on `brave://flags/#file-system-access-api`, and verify in João's Brave that the page can pick the drive, sees it leave and return, keeps access after a restart of Brave, and writes a file that the Kobo shows after ejecting
- [x] 1.2 Find the addresses of EPUB, MOBI and TXT files on `gutenberg.pglaf.org`, and verify that one book downloads in each format with the app's user agent

## 2. Pass book files on

- [x] 2.1 Give each site a method that turns a book and a format into a file address, and verify with tests that invalid books, formats and web addresses give nothing
- [x] 2.2 Add `/file`, which passes the file on in blocks, and verify with tests against a local stand-in site: complete file, unknown length, 404, 502, and a file that breaks off halfway
- [x] 2.3 Verify that memory use of the app stays steady while a 200 MB file from the stand-in site passes through
- [x] 2.4 Update the README on which files pass through the Pi, and verify it matches the behaviour of `/file`

## 3. Prepare the button

- [x] 3.1 Add the function for file names, and verify with tests for forbidden characters, a missing author, accents and a 300-character title
- [x] 3.2 Add the hidden "Load to Kobo" button to each result, and verify with tests which formats it offers, which one is selected, and that a book with only AZW3 has none

## 4. Connect and recognise the Kobo

- [x] 4.1 Add `kobo.js` with the "Connect Kobo" button, the picker, the check for `.kobo` and the remembered drive, and verify in Chromium with a stand-in folder that a Kobo is accepted and another folder is refused
- [x] 4.2 Show and hide the load buttons as the Kobo comes and goes, and verify in Chromium that both happen within 5 seconds
- [x] 4.3 Verify in Chromium that at a plain HTTP address of another host the page shows no Kobo controls and has no script errors
- [x] 4.4 Show the Brave setting when it is off, and verify in Chromium, with `navigator.brave` present and the picker removed, that the page shows it instead of the button
- [ ] 4.5 Describe the browsers, the Brave setting, HTTPS, "Allow on every visit" and the `/run/media` workaround in the README and on the page, and verify the workaround's commands on a Linux system

## 5. Load a book

- [x] 5.1 Add the dialog with the formats, progress and cancel, and verify in Chromium that the file arrives complete in `bookloader`
- [x] 5.2 Ask before replacing a file, and verify in Chromium that cancelling leaves the old file unchanged
- [x] 5.3 Report failures, and verify in Chromium that a site that fails halfway and a folder that disappears both give a message and leave no book file
- [x] 5.4 Describe loading and ejecting in the README, and verify the steps against the page

## 6. Chrome on Android

- [x] 6.1 Show the button in Chrome on Android, without the help for Linux or Brave, and verify in Chromium with an Android user agent
- [ ] 6.2 After the merge, verify with João on an Android phone that the page can pick the Kobo, sees it leave and return, and loads a book that opens on the Kobo

## 7. Check it as a whole

- [x] 7.1 Run `python3 -m unittest` and `shellcheck deploy/*.sh`, and verify that both pass
- [ ] 7.2 After the merge, verify with João on the real page that one book from each site loads and opens on the Kobo

# Spec Delta

## Purpose

Lets a user put a book from the search results straight onto a Kobo that is connected to the computer or phone that has the page open.

## ADDED Requirements

### Requirement: Offer the Kobo connection where it can work
The page SHALL offer to connect a Kobo only when the browser lets the page write to a folder that the user picks. Everything else on the page MUST work the same without it.

#### Scenario: Supported browser over HTTPS
- **WHEN** the user opens the page in Chrome on a computer at an HTTPS address
- **THEN** the page shows a "Connect Kobo" button

#### Scenario: Chrome on Android
- **WHEN** the user opens the page in Chrome 132 or later on Android at an HTTPS address
- **THEN** the page shows a "Connect Kobo" button

#### Scenario: Brave with the setting off
- **WHEN** the user opens the page in Brave on a computer at an HTTPS address, and Brave's setting for access to files is off
- **THEN** the page shows which Brave setting to turn on, instead of the "Connect Kobo" button

#### Scenario: Browser or address without support
- **WHEN** the user opens the page in Firefox, on an iPhone, or at a plain HTTP address of another device
- **THEN** the page shows no Kobo controls, and the download buttons work as before

### Requirement: Connect a Kobo by picking its drive
The page SHALL let the user pick the Kobo's drive, and MUST accept it only when it is the root of a Kobo.

#### Scenario: The Kobo is picked
- **WHEN** the user presses "Connect Kobo", picks the Kobo's drive and allows changes to it
- **THEN** the page shows that the Kobo is connected

#### Scenario: Another folder is picked
- **WHEN** the user picks a folder that is not the root of a Kobo
- **THEN** the page says that it is not a Kobo, writes nothing to it, and lets the user pick again

#### Scenario: Nothing is picked
- **WHEN** the user closes the picker, or the browser refuses the folder
- **THEN** the page stays not connected, and points to help for a drive that the browser refuses

### Requirement: Recognise a known Kobo
The page SHALL remember the Kobo's drive in that browser and, while the browser still allows access, show within 5 seconds whether it is connected, without a click.

#### Scenario: Kobo plugged in while the page is open
- **WHEN** the browser still allows access and the user connects the remembered Kobo
- **THEN** within 5 seconds the page shows that it is connected and shows the load buttons

#### Scenario: Kobo unplugged
- **WHEN** the connected Kobo is removed
- **THEN** within 5 seconds the page shows that it is not connected and hides the load buttons

#### Scenario: Access has to be allowed again
- **WHEN** the browser asks for permission again on a later visit
- **THEN** the "Connect Kobo" button asks for that permission, without picking the drive again

### Requirement: Show a load button for each suitable book
While a Kobo is connected, the page SHALL show a "Load to Kobo" button for each book that has a format the Kobo can open: EPUB, PDF, MOBI or TXT.

#### Scenario: Suitable book
- **WHEN** a Kobo is connected and a result has EPUB and AZW3
- **THEN** the result has a "Load to Kobo" button in addition to its download buttons

#### Scenario: No suitable format
- **WHEN** a Kobo is connected and a result has only AZW3
- **THEN** the result has no "Load to Kobo" button

### Requirement: Select the format in a dialog
The "Load to Kobo" button SHALL open a dialog with the book's title and the formats of that book that the Kobo can open. One format MUST already be selected.

#### Scenario: Search without a format
- **WHEN** the user opens the dialog for a book with EPUB, PDF and AZW3 after a search for any format
- **THEN** the dialog offers EPUB and PDF, with EPUB selected

#### Scenario: Search with a format
- **WHEN** the user searched for PDF and opens the dialog for a book with EPUB and PDF
- **THEN** PDF is selected

#### Scenario: Dialog closed
- **WHEN** the user cancels the dialog before loading
- **THEN** nothing is written to the Kobo

### Requirement: Save the book in the bookloader folder
The page SHALL save the file in the folder `bookloader` at the root of the Kobo, and MUST create that folder when it is missing.

#### Scenario: First book
- **WHEN** the user loads a book onto a Kobo without a `bookloader` folder
- **THEN** the folder is created and has the complete file

#### Scenario: Book loaded
- **WHEN** the file is completely written
- **THEN** the dialog says so, and asks the user to eject the Kobo before unplugging it

### Requirement: Give files a readable and valid name
The file name SHALL consist of the book's title, its author when known, its site and the extension of the format. It MUST be valid on the Kobo's drive.

#### Scenario: Characters that the drive does not allow
- **WHEN** the user loads "Who? What/Where: A Book" as EPUB
- **THEN** the file name has none of the characters `\ / : * ? " < > |` and ends in `.epub`

#### Scenario: Very long title
- **WHEN** the title has 300 characters
- **THEN** the file name is shortened, and keeps its extension

### Requirement: Ask before replacing a file
The page MUST NOT replace a file in the `bookloader` folder unless the user confirms it.

#### Scenario: The book is already there
- **WHEN** the user loads a book in a format that is already in the folder
- **THEN** the dialog says so and offers to replace the file or cancel

### Requirement: Report a failed load
When a load fails, the page SHALL say what went wrong and let the user try again. It MUST NOT leave part of a book under the book's name.

#### Scenario: The site does not answer
- **WHEN** the book's site does not deliver the file
- **THEN** the dialog says that the site did not answer, and no book file is added

#### Scenario: Kobo removed or full
- **WHEN** the Kobo is unplugged or runs out of space during a load
- **THEN** the dialog says that the book was not saved
- **AND** an empty file that remains does not count as the book on the next load

### Requirement: Pass on only files of the book sites
The app SHALL deliver a book's file to the page only for a site it searches, a book name or number that is valid there, and a format that the site has. It MUST NOT accept a web address, and MUST NOT keep the file.

#### Scenario: Valid book
- **WHEN** the page asks for a Project Gutenberg book as EPUB
- **THEN** the app delivers that file

#### Scenario: Anything else
- **WHEN** a request has an unknown site, a web address as the book, or a format that the site does not have
- **THEN** the app answers "not found" and contacts no other server

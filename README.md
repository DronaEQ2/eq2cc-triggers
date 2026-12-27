# eq2cc triggers

The library of triggers for [EQ2 Combat Companion](https://github.com/DronaEQ2/eq2cc), a damage meter for EverQuest II. Players send in what warns them of a boss or counts down a buff, and everybody can pick from it.

**[See all triggers](TRIGGERS.md)**, by class and by zone. You need no account to read them.

## Use them

1. In eq2cc, click the bell and open the tab **Library**.
2. Switch it on. It is off at first, because eq2cc has to download the list from here.
3. Pick a zone or a class, tick what you want and press **Add**.

What you add becomes your own: change it as you like. What you have already is never overwritten.

## Send in yours

1. In the tab **Library**, press **Send in yours** and tick what should go along.
2. Your browser opens a page here with everything filled in. Press the green button. You need a free account on GitHub.
3. A small program lists under it what you sent. Then a person looks at it. That can take some days.

No account? **Copy as text** in eq2cc, and give the text to somebody who has one.

**What goes along:** the trigger, its time, and the nickname you typed, if any. Your account on GitHub is seen on the page you send it in with, as with everything on GitHub.

**What must not go in:** names of players, rude words, addresses of websites. eq2cc asks you when it finds a name it knows.

Whoever sends something in agrees that everybody may use, change and pass it on, under the [licence](LICENSE) of this project.

## The same trigger twice

If two people listen for the same thing in the same place, it is one entry in eq2cc. Their times are put together, and if their words differ, you choose. Sending in something that is there already is useful: it shows that it still works.

To change the words of your own, change them in eq2cc and send it in again. Only the account that sent something in can change it. Once others have confirmed your words, the new ones stand beside them.

## Something is wrong with one

In eq2cc, click the trigger in the library and then **Something is wrong with it**.

## A library of your own, for a guild

Any public project on GitHub with a file `library.json` at the top is a library. In eq2cc, **Save as file** makes such a file: name it `library.json` and upload it. Your members add the address in **Settings**, **Library**.

If they should be able to send in too, copy the files of this project into yours. In the settings of your project, **Issues** and **Actions** have to be on.

## For whoever looks after this

- Under each issue with triggers, the program writes what is in it, in words. Read all of it: the program finds what is broken, but not what is rude, and only some names.
- Write `add` as a comment to put all of it in, or `add 1 3` for only those numbers. It then closes the issue. This works on a phone too.
- If the text was changed after the list was written, nothing is added, and there is a new list to look at.
- To take one out, delete its line in [library.json](library.json). Each trigger is one line, and the last one has no comma behind it. The page [TRIGGERS.md](TRIGGERS.md) follows by itself, so never change that one.
- The program is [tools/library.py](tools/library.py). It never runs anything that was sent in. Try it with `python tests/test_library.py`.

EverQuest II belongs to Daybreak Game Company. This project has nothing to do with them.

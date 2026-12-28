# Change the Icon

`scripts/make_android_icon.py` generates `ic_foreground.xml`, the icon for notifications and the favicon of the page. It
takes the background colour from `ic_background.xml` in `android/app/src/main/res/drawable/`. The Kanji is cut out of
the speech bubble, so the foreground is also the monochrome layer for themed icons.

1. Download `NotoSerifJP-Black.otf` from <https://github.com/notofonts/noto-cjk> (`Serif/SubsetOTF/JP`) to a folder
   outside of the repository.
2. Change the constants in the script or the colour in `ic_background.xml`.
3. Run the script in the root of the repository and build the app again:

   ```bash
   uv run --with fonttools python scripts/make_android_icon.py --font-dir <folder>
   ```

# Update the Japanese Definitions

Every update adds about 6 MB to the repository.

1. Download the two files that the docstring of `scripts/build_dictionary.py` names to a folder outside of the
   repository.
2. Create the database, which takes about two minutes:

   ```bash
   uv run python -m scripts.build_dictionary <entries> <dump>
   ```

3. Change the date in the section "Data Sources and Licences" of the [README](../../README.md).
4. Run `uv run python -m scripts.check_project` and `uv run pytest`.

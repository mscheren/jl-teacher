"""Instructions for models that cannot be forced to answer in a given structure."""

ANSWER_FORMAT = """Answer only with one JSON object that matches the following JSON schema. Write no text before or \
after it. The descriptions in the schema are instructions for the values.

{schema}"""

INVALID_ANSWER = """Your answer does not match the JSON schema:

{problems}

Answer again with the complete, corrected JSON object only."""

# Curriculum content (DEMO, UNREVIEWED)
- lessons/*.yaml: one file per lesson (objectives, German examples, Urdu + English explanation, exercises, summary)
- vocabulary.yaml: word list with article, plural, Urdu and English meanings, example sentence
Everything is validated on load (apps/api/app/curriculum/content_models.py).
Nothing here is authoritative until a qualified German teacher approves it. Edit, then run: python -m app.curriculum.seed
Exercise types: multiple_choice, fill_blank, word_order, matching. Each exercise has a tag (articles, accusative, verb_conjugation, word_order, vocabulary, ...) used by the revision engine.
Tip: always quote "no", "yes", "on", "off" in YAML, or they become booleans. The validator will tell you which file is wrong.

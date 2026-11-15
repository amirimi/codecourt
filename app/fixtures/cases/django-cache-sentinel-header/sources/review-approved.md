Thank you @wassef911 this looks great 🥳 

Before I merge this, I saw in the ticket that it mentions how ticket-15855 should be resolved before this change
That ticket has quite a mature patch which would need cleaning up, applying to main, and then the following [open suggestions](https://github.com/django/django/pull/7229#pullrequestreview-7330859)
- Adding a release note to 5.2 within the "Miscellaneous" section and maybe adding some `.. versionchanged:: 5.2` notes
- Confirming whether it is still necessary to have UpdateCacheMiddleware at the top of the middlewares list after applying that change (and if not [updating the docs](https://docs.djangoproject.com/en/5.0/topics/cache/#order-of-middleware))

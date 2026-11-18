.PHONY: test test-desktop test-mobile typecheck desktop

test: test-desktop test-mobile

test-desktop:
	python3 -m unittest discover -s desktop/tests -t desktop

test-mobile:
	cd mobile && npm test

typecheck:
	cd mobile && npm run typecheck

desktop:
	cd desktop && python3 -m chatter serve --port 47331

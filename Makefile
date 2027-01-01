.PHONY: setup generate-courses version-bump build-deploy install-ios

# Everything a fresh checkout needs. ~/.agents/bin/new-worktree runs it in each new worktree.
setup:
	npm ci --silent

generate-courses:
	@echo "Generating courses.json..."
	node scripts/generateCourses.js 

version-bump:
	@echo "Bumping minor version..."
	@VERSION=$$(jq -r '.expo.version' app.json) && \
	MAJOR=$$(echo $$VERSION | cut -d. -f1) && \
	MINOR=$$(echo $$VERSION | cut -d. -f2) && \
	PATCH=$$(echo $$VERSION | cut -d. -f3) && \
	NEW_MINOR=$$((MINOR + 1)) && \
	NEW_VERSION="$$MAJOR.$$NEW_MINOR.$$PATCH" && \
	jq '.expo.version = "'"$$NEW_VERSION"'"' app.json > tmp.json && mv tmp.json app.json && \
	echo "Version bumped to $$NEW_VERSION" && \
	echo "Removing ios.buildNumber since EAS is managing it remotely..." && \
	jq 'del(.expo.ios.buildNumber)' app.json > tmp.json && mv tmp.json app.json

build-deploy:
	@echo "Building for iOS..."
	npm run build:ios
	@echo "Submitting to TestFlight..."
	npm run submit:ios

bump-and-build: version-bump build-deploy 
# Builds a Release build locally and installs it on the connected iPhone (no EAS)
install-ios:
	@scripts/install_ios.sh

# The sync API (server/): run it locally on a SQLite file (server/dialed-dev.db) with dev login enabled, or run its tests.
.PHONY: server-dev server-test
server-dev:
	cd server && ALLOW_DEV_LOGIN=1 uv run uvicorn dialed_api.app:app --reload --port 8000

server-test:
	cd server && uv run pytest -q

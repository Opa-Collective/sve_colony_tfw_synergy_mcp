.PHONY: init doctor up full-up down status logs validate self-feed janitor
init:
	./colony.sh init
doctor:
	./colony.sh doctor
up:
	./colony.sh up
full-up:
	./colony.sh full-up
down:
	./colony.sh down
status:
	./colony.sh status
logs:
	./colony.sh logs
validate:
	./colony.sh validate
self-feed:
	./colony.sh self-feed
janitor:
	./colony.sh janitor-scan .

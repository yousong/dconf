#!/bin/bash -e

. "$TOPDIR/env.sh"

# Agent skills are authored under data/_agents/skills/<name>/ (each holds a
# SKILL.md). config() exposes them to tooling by symlinking every skill dir
# into $o_homedir/.agents/skills, pointing back at this repo.

SKILLS_SRC="$DATA_DIR/_agents/skills"
SKILLS_DST="$o_homedir/.agents/skills"

collect() {
	# Skills are version-controlled in this repo, nothing to gather back.
	:
}

config() {
	[ -d "$SKILLS_SRC" ] || return 0
	mkdir -p "$SKILLS_DST"

	# Link each skill in $SKILLS_SRC into $SKILLS_DST, pointing back here.
	local src name dst
	for src in "$SKILLS_SRC"/*; do
		[ -d "$src" ] || continue
		name="$(basename "$src")"
		dst="$SKILLS_DST/$name"
		ln -sfn "$src" "$dst"
		__info "linked skill $name -> $src"
	done

	# Prune dangling links in $SKILLS_DST that point into $SKILLS_SRC: a skill
	# that was removed from the repo leaves a broken symlink behind.
	local link target
	for link in "$SKILLS_DST"/*; do
		[ -L "$link" ] || continue
		if [ -e "$link" ]; then
			continue
		fi
		target="$(readlink "$link")"
		case "$target" in
			"$SKILLS_SRC"/*)
				rm -f "$link"
				__info "pruned stale skill link $(basename "$link")"
				;;
		esac
	done
}

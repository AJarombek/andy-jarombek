#!/usr/bin/env bash
# Lines coded per language on this branch: additions minus deletions, against the
# merge base with BASE (default origin/main). Prints the Markdown table every PR
# description carries (see .github/pull_request_template.md).
#
# Generated files (lockfiles, Xcode project and user state), third-party code
# copied into vendor/ and binary files are left out; text files with no known
# language count as "Other".
#
# Usage: scripts/pr-lines.sh [BASE]
# Author: Andrew Jarombek
# Date: 12/22/2026

set -euo pipefail

base="${1:-origin/main}"

git diff --numstat --no-renames "$base...HEAD" | awk -F'\t' '
  function language(path,    name, n, parts, ext) {
    n = split(path, parts, "/")
    name = parts[n]
    if (name == "Dockerfile") return "Dockerfile"
    if (name == "Makefile") return "Makefile"
    if (name == "Gemfile") return "Ruby"
    n = split(name, parts, ".")
    ext = (n > 1) ? tolower(parts[n]) : ""
    if (ext == "dockerfile") return "Dockerfile"
    if (ext == "py") return "Python"
    if (ext == "swift") return "Swift"
    if (ext == "ts" || ext == "tsx") return "TypeScript"
    if (ext == "js" || ext == "mjs" || ext == "cjs" || ext == "jsx") return "JavaScript"
    if (ext == "vue") return "Vue"
    if (ext == "svelte") return "Svelte"
    if (ext == "java") return "Java"
    if (ext == "rs") return "Rust"
    if (ext == "go") return "Go"
    if (ext == "rb") return "Ruby"
    if (ext == "r") return "R"
    if (ext == "tf" || ext == "hcl") return "HCL"
    if (ext == "sh" || ext == "bash" || ext == "zsh") return "Shell"
    if (ext == "html") return "HTML"
    if (ext == "css") return "CSS"
    if (ext == "scss" || ext == "sass") return "Sass"
    if (ext == "less") return "Less"
    if (ext == "md" || ext == "mdc") return "Markdown"
    if (ext == "yml" || ext == "yaml") return "YAML"
    if (ext == "json") return "JSON"
    if (ext == "toml") return "TOML"
    if (ext == "sql") return "SQL"
    if (ext == "plist" || ext == "entitlements" || ext == "xcprivacy" || ext == "xcscheme" || ext == "xml") return "XML"
    return "Other"
  }
  function generated(path) {
    return path ~ /^vendor\// \
      || path ~ /(^|\/)(uv\.lock|Pipfile\.lock|Podfile\.lock|\.terraform\.lock\.hcl|yarn\.lock|package-lock\.json|go\.sum|Gemfile\.lock|Cargo\.lock)$/ \
      || path ~ /\.(pbxproj|xcuserstate)$/ \
      || path ~ /\/xcuserdata\//
  }
  # Binary files report "-" for both counts.
  $1 == "-" || generated($3) { next }
  {
    lang = language($3)
    lines[lang] += $1 - $2
    total += $1 - $2
  }
  END {
    print "| Language | Lines Coded |"
    print "| --- | ---: |"
    fflush()
    cmd = "sort -t \"\t\" -k2,2nr"
    for (lang in lines) printf "%s\t%d\n", lang, lines[lang] | cmd
    close(cmd)
    printf "| **Total** | **%d** |\n", total
  }
' | awk -F'\t' 'NF == 2 { printf "| %s | %d |\n", $1, $2; next } { print }'

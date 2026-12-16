#!/usr/bin/env bash
set -eu
src="${1:?Shidare path}/src"
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
targets=(observe)
flags=(-O3 -std=c++20 -march=native -DNDEBUG -pthread -I "$src")
printf '%s\n' "$src"/{attacks,cpu_time,movegen,notation,path_text,position,rules,tsume,tsume_dfpn,tsume_dfpn_core,tsume_line_resolver,tsume_parallel_dfpn,tsume_proof_store,tsume_proof_table,tsume_session,tsume_solver}.cpp |
  xargs -P "${JOBS:-4}" -n 1 bash -ec 'g++ -O3 -std=c++20 -march=native -DNDEBUG -pthread -I "$0" -c "$2" -o "$1/$(basename "$2").o"' "$src" "$build"
for target in "${targets[@]}"; do
  g++ "${flags[@]}" "interest/$target.cpp" "$build"/*.o -o "./$target"
done

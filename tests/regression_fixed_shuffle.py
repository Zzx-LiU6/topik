"""Exercise the fixed map against an isolated production preview."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
from urllib.parse import urlsplit

from regression_r1c2 import archive
from regression_r1c3 import isolated, open_page
from smoke_production import expect, ready, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
MAP_ROUTE = "**/data/learning-maps/shuffled-v1.json"
MAP = json.loads((ROOT / "public/data/learning-maps/shuffled-v1.json").read_bytes())
VOCABULARY = (ROOT / "public/data/vocabulary.json").read_bytes()
CHECK_LOAD = """async () => {
  const paths = DanMeokLearningPaths;
  // The main program starts loading the map against the original response bytes.
  const source = await (await fetch('./data/vocabulary.json')).arrayBuffer();
  return paths.loadShuffledMap(allVocabularySets, source);
}"""


def fixed_paths_and_assessment(context, url):
    page = open_page(context, url)
    before = archive(page)
    assert page.evaluate(CHECK_LOAD) == {"ok": True}
    page.evaluate("""mapping => {
      const paths = DanMeokLearningPaths;
      const sequential = paths.initial();
      const sets = allVocabularySets;
      const byId = new Map(Object.values(sets).flat().map(word => [word.id, word]));
      const sameIds = (words, ids) => JSON.stringify(words.map(word => word.id)) === JSON.stringify(ids);
      const require = (condition, detail) => { if (!condition) throw Error(detail); };
      const shuffled = { ...sequential, mode: 'shuffled' };

      require(DanMeokValidation.usable(DanMeokValidation.validateLearningPath(
        shuffled, DanMeokValidation.vocabularyIndex(sets)
      )), 'V1.3 path validates');
      for (const [level, groups] of Object.entries(mapping.levels)) {
        const { first, last } = paths.levels[level];
        const path = { ...shuffled, level, positions: { primary: 1, intermediate: 91 } };
        require(paths.current(path) === first && paths.next(path) === first + 1, level + ' first/next');
        require(paths.current(path, 'primary') === 1 && paths.current(path, 'intermediate') === 91, 'dual cursors');
        require(sameIds(paths.words(sets, path), groups[first]), level + ' current group');
        for (let set = first; set <= last; set++) {
          const words = paths.words(sets, path, set);
          require(sameIds(paths.words(sets, sequential, set), sets[set].map(word => word.id)), 'sequential ' + set);
          require(sameIds(words, groups[set]), 'mapped order ' + set);
          require(words === paths.words(sets, path, set), 'stable load ' + set);
          require(words.every(word => word === byId.get(word.id)), 'original fields ' + set);
        }
        path.positions[level] = last;
        require(paths.next(path) === null && paths.words(sets, path).length === (level === 'primary' ? 11 : 15),
          level + ' last group');
      }

      const group = mapping.levels.primary['1'];
      const due = { status: 'mastered', nextReviewDate: '2025-01-08' };
      const crossLevelDue = sets[91][0].id;
      const progress = {[group[0]]: {status: 'permanent'}, [group[1]]: due, [crossLevelDue]: due};
      const pools = profile => DanMeokAssessmentRules.wordPools(sets, 'today', progress, 1, '2025-01-08', profile);
      require(sameIds(pools(shuffled).targets, [...group.slice(1), crossLevelDue]), 'shuffled today targets');
      require(sameIds(pools(shuffled).inScope, [...group, crossLevelDue]), 'shuffled today deduplication');
      const originalIds = sets[1].map(word => word.id);
      const expected = [...new Set([...originalIds, group[1], crossLevelDue])].filter(id => id !== group[0]);
      require(sameIds(pools(sequential).targets, expected), 'sequential today targets');
      for (const [mode, length] of [['primary', 1791], ['intermediate', 3635], ['all', 5426]]) {
        const pool = DanMeokAssessmentRules.wordPools(sets, mode, {}, null, '2025-01-08');
        require(pool.targets.length === length, mode + ' specialist pool');
      }
      try {
        pools(undefined);
        throw Error('today pool accepted no path');
      } catch (error) {
        require(error.code === 'MISSING_PATH', 'explicit today path');
      }
    }""", MAP)
    # Exercise the existing views with an in-memory path in this test page only.
    page.evaluate("""() => {
      state.learningPath = { ...DanMeokLearningPaths.initial(), mode: 'shuffled', level: 'intermediate' };
      renderHomeView();
    }""")
    expect(page.get_by_text("中级第 1 / 182 套")).to_be_visible()
    page.locator('[onclick="startLearnNew()"]').click()
    expect(page.locator("#flashcard")).to_have_attribute("data-word-id", MAP["levels"]["intermediate"]["91"][0])
    page.evaluate("goToOverview(); setLevelFilter('primary')")
    expect(page.get_by_text("全部 (1791)", exact=True)).to_be_visible()
    assert archive(page) == before
    # A reload uses the same published map and leaves the formal profile untouched.
    page.reload()
    ready(page)
    assert page.evaluate(CHECK_LOAD) == {"ok": True}
    assert page.evaluate("""() => {
      const paths = DanMeokLearningPaths;
      return paths.words(allVocabularySets, { ...paths.initial(), mode: 'shuffled' }).map(word => word.id);
    }""") == MAP["levels"]["primary"]["1"]
    assert archive(page) == before


def invalid_maps(context, url):
    page = open_page(context, url)
    before = archive(page)

    def wrong_value(path, value):
        variant = deepcopy(MAP)
        target = variant
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        return variant

    group = MAP["levels"]["primary"]["1"]
    missing_set = deepcopy(MAP)
    missing_set["levels"]["primary"]["89"] = missing_set["levels"]["primary"].pop("90")
    cases = (
        ("missing", "MAP_LOAD_FAILED", {"status": 404}),
        ("network failure", "MAP_LOAD_FAILED", None),
        ("damaged JSON", "MAP_INVALID_JSON", {"body": "{"}),
        ("unknown version", "MAP_UNSUPPORTED_VERSION", {"json": wrong_value(("mappingVersion",), 99)}),
        ("wrong mode", "MAP_UNSUPPORTED_VERSION", {"json": wrong_value(("mode",), "sequential")}),
        ("wrong source", "MAP_SOURCE_MISMATCH", {"json": wrong_value(("sourceSha256",), "0" * 64)}),
        ("unknown ID", "MAP_INVALID_MEMBERS", {"json": wrong_value(("levels", "primary", "1", 0), "unknown")}),
        ("duplicate ID", "MAP_INVALID_MEMBERS", {"json": wrong_value(("levels", "primary", "1", 0), group[1])}),
        ("cross-level ID", "MAP_INVALID_MEMBERS", {"json": wrong_value(
            ("levels", "primary", "1", 0), MAP["levels"]["intermediate"]["91"][0])}),
        ("omitted ID and short set", "MAP_INVALID_MEMBERS", {"json": wrong_value(("levels", "primary", "1"), group[1:])}),
        ("missing set number", "MAP_INVALID_MEMBERS", {"json": missing_set}),
        ("different valid permutation", "MAP_IDENTITY_MISMATCH", {"json": wrong_value(
            ("levels", "primary", "1"), list(reversed(group)))}),
    )
    for label, code, response in cases:
        page.route(MAP_ROUTE, lambda route: route.abort() if response is None else route.fulfill(**response))
        page.reload()
        ready(page)
        assert page.evaluate(CHECK_LOAD)["code"] == code, label
        assert page.evaluate("""() => {
          const paths = DanMeokLearningPaths;
          const path = paths.initial();
          if (paths.words(allVocabularySets, path)[0].id !== 'set1-1') return 'sequential changed';
          try {
            paths.words(allVocabularySets, { ...path, mode: 'shuffled' });
            return 'returned a group despite the error';
          } catch (error) {
            return error.code;
          }
        }""") == code, label
        expect(page.get_by_text("本套已学 0 / 20 词")).to_be_visible()
        assert archive(page) == before, label
        page.unroute(MAP_ROUTE)

    # A parse-equivalent source with different bytes must also be rejected.
    page.route("**/data/vocabulary.json",
               lambda route: route.fulfill(body=VOCABULARY + b"\n", content_type="application/json"))
    page.reload()
    ready(page)
    assert page.evaluate(CHECK_LOAD)["code"] == "MAP_SOURCE_MISMATCH"
    assert archive(page) == before


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:4173/")
    parser.add_argument("--chromium")
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/"
    assert urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1")
    with sync_playwright() as pw, pw.chromium.launch(executable_path=args.chromium) as browser:
        for case in (fixed_paths_and_assessment, invalid_maps):
            context, errors = isolated(browser, base)
            with context:
                case(context, base)
                assert not errors, errors
                print("PASS", case.__name__, flush=True)

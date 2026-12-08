# -*- coding: utf-8 -*-
"""Самопроверка репозитория перевода 2ClauZ (python 3, без сторонних зависимостей).

Запуск из КОРНЯ репозитория:
    python -X utf8 selftest.py
Опционально (расширенные проверки):
    --game <папка игры RimWorld> --workshop <steamapps/workshop/content/294100>
        (в) сверяет каждый defName из наших переводов модов с текущими дефами
            установленных модов и ванили игры;
    --stage <папка stage/ClauZ_RU_ModsPack>
        (г) сверяет stage-копии с файлами репозитория побайтово.
Всегда:
    (д) каждая строка правил имён (DefInjected/RulePackDef) проходит регулярку игры Rule_String;
        менять текст правил под свой синтаксис нельзя — битая строка превращается в правило
        без ключа и роняет сборку названий при генерации мира.
Без параметров пункты (в)/(г) помечаются SKIP (проверка не зависит от машины).
Код выхода: 1 — есть провалы (FAIL), 0 — иначе.
"""
import os
import re
import sys
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.abspath(__file__))
MODSPACK = os.path.join(REPO, "ModsPack")

results = []  # (status, code, msg): status in OK/SKIP/FAIL


def report(status, code, msg):
    print("[%s] %s %s" % (status, code, msg))
    results.append((status, code, msg))


def check(code, ok, msg):
    report("OK" if ok else "FAIL", code, msg)


def skip(code, msg):
    report("SKIP", code, msg)


def walk_files(root, prune=()):
    """Рекурсивный список файлов; prune — имена папок, которые не спускаем."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d.casefold() not in prune]
        for f in filenames:
            out.append(os.path.join(dirpath, f))
    return out


HEAVY = ("textures", "sounds", "audio", "assemblies", "source", "about", "icons",
         "shaders", "languages", "definjected", "keyed")

# Префиксы defName, которые моды создают кодом (в XML их нет; проверяются только в игре):
# AllowTool/TDFindLib/Replace Stuff печатают version-маркеры из C#.
CODE_DEF_PREFIXES = ("AllowTool_", "TDFindLib_", "Uuugggg_")


def parse_all_xml(label, root_dir):
    """(а) Все XML в папке парсятся."""
    if not os.path.isdir(root_dir):
        check(label, False, "папка не найдена: %s" % root_dir)
        return
    files = [p for p in walk_files(MODSPACK) if p.lower().endswith(".xml")] if root_dir == MODSPACK else \
            [p for p in walk_files(root_dir) if p.lower().endswith(".xml")]
    bad = []
    for p in files:
        try:
            ET.parse(p)
        except Exception as e:
            bad.append("%s (%s)" % (os.path.relpath(p, REPO), e))
    check(label, not bad, "XML парсятся: %d/%d%s" % (len(files) - len(bad), len(files),
          ("; битые: " + "; ".join(bad[:5])) if bad else ""))


def check_cond_folders():
    """(б) Каждая условная папка из LoadFolders.xml существует и содержит файлы перевода."""
    lf = os.path.join(MODSPACK, "LoadFolders.xml")
    if not os.path.isfile(lf):
        check("б", False, "нет ModsPack/LoadFolders.xml")
        return
    try:
        root = ET.parse(lf).getroot()
    except Exception as e:
        check("б", False, "LoadFolders.xml не парсится: %r" % e)
        return
    folders = set()
    for li in root.iter("li"):
        if li.text is None:
            continue
        name = li.text.strip()
        if not name or name == "/":
            continue
        cond = any((a or "").startswith("IfMod") for a in li.attrib)
        if cond:
            folders.add(name.replace("\\", "/").strip("/"))
    if not folders:
        check("б", False, "в LoadFolders.xml нет условных папок")
        return
    bad = []
    for rel in sorted(folders):
        d = os.path.join(MODSPACK, rel.replace("/", os.sep))
        if not os.path.isdir(d):
            bad.append("%s (папки нет)" % rel)
            continue
        n = sum(1 for p in walk_files(d) if p.lower().endswith(".xml"))
        if n == 0:
            bad.append("%s (нет xml)" % rel)
    check("б", not bad, "условных папок: %d, все существуют и непусты%s" %
          (len(folders), ("; проблемы: " + "; ".join(bad)) if bad else ""))


def collect_defnames_from_defs(mod_dir, in_defs_root=False):
    """defName'ы из Defs-поддеревьев (тяжёлые папки пропускаются).

    in_defs_root=True — сканируем папку, которая САМА есть <...>/Defs (ваниль игры):
    сегмент "defs" в относительных путях уже отрезан, фильтр не применяется.
    """
    names = set()
    for p in walk_files(mod_dir, prune=HEAVY):
        if not p.lower().endswith(".xml"):
            continue
        if not in_defs_root:
            rel = os.path.relpath(p, mod_dir).replace(os.sep, "/").casefold()
            # Дефы живут и в Defs, и в Patches (условные патчи модов тоже объявляют defName).
            if not any(seg in ("defs", "patches") for seg in rel.split("/")):
                continue
        try:
            root = ET.parse(p).getroot()
        except Exception:
            continue
        for child in root:
            for sub in child.iter("defName"):
                v = (sub.text or "").strip()
                if v:
                    names.add(v)
    return names


def check_defnames(game, workshop):
    """(в) Каждый defName из наших переводов мод-пака есть в текущих дефах модов/ванили."""
    if not game or not workshop:
        skip("в", "не заданы --game/--workshop: сверка defName с дефами модов пропущена")
        return
    if not os.path.isdir(game):
        check("в", False, "папка игры не найдена: %s" % game)
        return
    if not os.path.isdir(workshop):
        check("в", False, "папка Workshop не найдена: %s" % workshop)
        return
    mod_dirs = []
    for base in (workshop, os.path.join(game, "Mods")):
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            d = os.path.join(base, name)
            if not os.path.isdir(d):
                continue
            if os.path.isfile(os.path.join(d, "About", "About.xml")) or \
               os.path.isfile(os.path.join(d, "Common", "About", "About.xml")):
                mod_dirs.append(d)
    all_defs = set()
    for d in mod_dirs:
        all_defs |= collect_defnames_from_defs(d)
    data = os.path.join(game, "Data")
    if os.path.isdir(data):
        for module in sorted(os.listdir(data)):
            defs_dir = os.path.join(data, module, "Defs")
            if os.path.isdir(defs_dir):
                all_defs |= collect_defnames_from_defs(defs_dir, in_defs_root=True)
    if not all_defs:
        check("в", False, "не собран ни один defName (дефы модов/ванили не найдены)")
        return
    ours = set()
    our_files = 0
    for p in walk_files(MODSPACK):
        rel = os.path.relpath(p, MODSPACK).replace(os.sep, "/")
        cf = rel.casefold()
        if "/definjected/" not in cf or not p.lower().endswith(".xml"):
            continue
        our_files += 1
        try:
            root = ET.parse(p).getroot()
        except Exception:
            continue
        for el in root.iter():
            if el.tag == "LanguageData":
                continue
            ours.add(el.tag.split(".", 1)[0])
    missing = sorted(dn for dn in ours if dn not in all_defs)
    # Дефы, создаваемые КОДОМ модов (нет ни в Defs, ни в Patches XML): AllowTool/TDFindLib
    # создают version-маркеры из C#. Их нельзя проверить без запуска игры — не считаем провалом.
    code_defs = [dn for dn in missing if dn.startswith(CODE_DEF_PREFIXES)]
    missing = [dn for dn in missing if not dn.startswith(CODE_DEF_PREFIXES)]
    check("в", not missing,
          "defName из наших файлов (%d шт. в %d файлах) vs дефы %d модов+ваниль (%d имён): "
          "отсутствуют %d%s; код-дефы вне XML (AllowTool/TDFindLib и т.п.): %d%s" %
          (len(ours), our_files, len(mod_dirs), len(all_defs), len(missing),
           (": " + ", ".join(missing[:10])) if missing else "",
           len(code_defs), (" (" + ", ".join(code_defs[:6]) + ")") if code_defs else ""))


def check_stage(stage):
    """(г) Stage-копии побайтово равны файлам репозитория."""
    if not stage:
        skip("г", "не задан --stage: сверка stage-копий пропущена")
        return
    if not os.path.isdir(stage):
        check("г", False, "папка stage не найдена: %s" % stage)
        return
    bad = []
    n = 0
    for p in walk_files(stage):
        rel = os.path.relpath(p, stage)
        repo_file = os.path.join(MODSPACK, rel)
        n += 1
        if not os.path.isfile(repo_file):
            bad.append("%s (нет в репо)" % rel)
            continue
        with open(p, "rb") as f1, open(repo_file, "rb") as f2:
            if f1.read() != f2.read():
                bad.append("%s (отличается)" % rel)
    check("г", not bad, "stage-файлов %d, побайтово совпадают с репо%s" %
          (n, ("; отличия: " + "; ".join(bad[:5])) if bad else ""))


# Регулярка игры Verse.Grammar.Rule_String (сборка 1.7.5028): ключевое слово, необязательный список
# параметров СРАЗУ за ним, необязательные пробелы, стрелка, вывод. Пустой вывод допустим (так в официальном
# переводе делают «необязательные» части: maybeInsult(p=3)->). Не проходят, например,
# terrain_word(p=2)_mas->… (суффикс после параметров) и r_name-(p=0.4)>… (нет стрелки).
RULE_RE = re.compile(r"""^
(?P<keyword>[a-zA-Z0-9_/]+)
(?:
  \(
  (?:
    [ ]*
    (?P<paramname>[a-zA-Z0-9_/]+)
    (?P<paramoperator>==|=|!=|>=|<=|>|<|\[less_than\]|\[greater_than\])
    (?P<paramvalue>[^\,\)]*)
    ,?
  )*
 \)?
)?
[ ]*
->(?P<output>.*)
$""", re.VERBOSE | re.DOTALL)


def check_rule_syntax():
    """(д) Каждая строка правил (*rulePack.rulesStrings) в наших файлах проходит регулярку игры."""
    bad, total = [], 0
    for p in walk_files(REPO):
        rel = os.path.relpath(p, REPO).replace(os.sep, "/").casefold()
        if not p.lower().endswith(".xml") or "/definjected/rulepackdef/" not in rel:
            continue
        try:
            root = ET.parse(p).getroot()
        except Exception:
            continue
        for el in root:
            if not el.tag.endswith(".rulePack.rulesStrings"):
                continue
            for li in el.iter("li"):
                total += 1
                raw = (li.text or "").strip()
                if not RULE_RE.match(raw):
                    bad.append("%s: %s" % (os.path.relpath(p, REPO), raw[:80]))
    check("д", not bad, "строки правил проходят регулярку Rule_String: %d/%d%s" % (
        total - len(bad), total, ("; битые: " + "; ".join(bad[:5])) if bad else ""))


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Самопроверка репозитория перевода 2ClauZ")
    ap.add_argument("--game", help="папка игры RimWorld")
    ap.add_argument("--workshop", help="steamapps/workshop/content/294100")
    ap.add_argument("--stage", help="папка stage/ClauZ_RU_ModsPack для сверки с репо")
    args = ap.parse_args()

    print("Самопроверка репозитория: %s" % REPO)
    parse_all_xml("а", MODSPACK)          # (а) все XML в ModsPack парсятся
    check_cond_folders()                   # (б) условные папки из LoadFolders.xml
    check_rule_syntax()                    # (д) строки правил имён проходят регулярку игры
    check_defnames(args.game, args.workshop)  # (в) defName против дефов модов
    check_stage(args.stage)                # (г) stage-копии == репо

    fails = [r for r in results if r[0] == "FAIL"]
    skips = [r for r in results if r[0] == "SKIP"]
    print("\nИТОГ: OK=%d SKIP=%d FAILED=%d" % (len(results) - len(fails) - len(skips), len(skips), len(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Bind 0.6.1 evidence to the exact downloadable native builds."""
from pathlib import Path
import hashlib,json,shutil,tomllib
ROOT=Path(__file__).resolve().parents[1];ART=ROOT/'artifacts';DOC=ROOT/'docs';OUT=ROOT.parent/'deliverables'
VERSION=tomllib.loads((ROOT/'Cargo.toml').read_text())['workspace']['package']['version']
assert VERSION=='0.6.1'
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def load(name):return json.loads((ART/name).read_text())
def passed(r):
 assert not r.get('errors') and not r.get('failure'),r
 checks=r.get('checks',r.get('assertions',[]));assert checks
 assert all(bool(c) if isinstance(c,str) else c.get('ok',c.get('passed',False))for c in checks)
 return len(checks)
native=load('native-audit-v061.json');frozen=load('final-web-v061.json');rust=load('rust-v061.json')
assert native['version']==VERSION and native['assets']==frozen
for name,item in frozen.items():assert sha(ROOT/'web'/name)==item['sha256'],name
for kind,path,field in [('linux',ROOT/'target/release/abyss-server','sha256'),('windows',ROOT/'desktop/target/x86_64-pc-windows-gnu/release/abyss-fleet.exe','sha256'),('android',ART/'android/ABYSS-FLEET-Android-arm64.apk','apk_sha256')]:
 assert sha(path)==native[kind][field],kind
assert rust['version']==VERSION and rust['passed']>=150 and rust['failed']==0
assert rust['passed']==sum(rust['suite_counts'])
assert sha(ROOT/rust['log'])==rust['log_sha256']
for name,digest in rust['source_hashes'].items():assert sha(ROOT/name)==digest,name
paths={
 'ui':('ui-v061/report.json','validation-ui-v061.json'),
 'profile':('profile-v061/report.json','validation-profile-v061.json'),
 'deployment':('deployment-v061/report.json','validation-deployment-v061.json'),
 'scene_cursor':('scene-cursor-v061/report.json','validation-scene-cursor-v061.json'),
 'salvo':('salvo-ui-v061/report.json','validation-salvo-v061.json'),
}
reports={key:load(source)for key,(source,_)in paths.items()}
counts={key:passed(r)for key,r in reports.items()}
for key,r in reports.items():
 assert r.get('version')==VERSION,key
 for name,digest in r['source_sha256'].items():assert frozen[name]['sha256']==digest,(key,name)
 if 'source_sha256_at_start' in r:assert r['source_sha256_at_start']==r['source_sha256'],key
assert reports['salvo'].get('binary_sha256',reports['salvo'].get('server_binary_sha256'))==native['linux']['sha256']
assert not reports['salvo'].get('source_preview',False)
bibata=json.loads((ROOT/'web/cursors/bibata/SOURCE.json').read_text())
for item in bibata['files']:assert sha(ROOT/item['local_path'])==item['sha256'],item['local_path']
assert (DOC/'licenses/Bibata-GPL-3.0.txt').read_bytes()==(ROOT/'web/cursors/bibata/LICENSE.txt').read_bytes()
previous=load('final-web-v060.json')
unchanged_audio={name:item['sha256']for name,item in previous.items()if name=='audio.js' or name.startswith('audio/')}
assert all(frozen[name]['sha256']==digest for name,digest in unchanged_audio.items())
for source,target in paths.values():shutil.copy2(ART/source,DOC/target)
report={'version':VERSION,'date':'2026-12-07','rust':rust,'native':native,
 'checks':{key:{'passed':counts[key],'file':paths[key][1],'sha256':sha(DOC/paths[key][1]),'scope':r.get('scope','')}for key,r in reports.items()},
 'release_binary_tests':['salvo'],'controlled_client_tests':['ui','deployment','scene_cursor'],'pure_profile_test':'profile',
 'bibata':bibata,'unchanged_audio_since_v060':unchanged_audio,'video_created':False,'vps_deployed':False,'windows_device_run':False,'android_device_run':False}
(DOC/'validation-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
text=f'''# Проверка сборки ABYSS FLEET {VERSION}

Дата подготовки: 7 декабря 2026 года.

Выпуск исправляет выбор и перенос корабля из палитры, заменяет форму курсора на Bibata Modern, задаёт бирюзовый стандартный цвет и вводит новую линейную цену многозарядного залпа. Клиент и сервер обновляются вместе.

## Результаты

| Проверка | Результат |
| --- | --- |
| Rust: правила, сервер и HTTP | {rust['passed']} тестов, 0 ошибок: 81 ядра и 69 сервера |
| Интерфейс и курсор | {counts['ui']} проверок настоящего UI с управляемым API |
| Профиль | {counts['profile']} проверок значений по умолчанию, сохранённых цветов, применения и импорта |
| Расстановка | {counts['deployment']} проверок мыши, клавиатуры и настоящих CDP touch-жестов |
| Союзный курсор | {counts['scene_cursor']} проверок геометрии, цвета, точки указания, масштаба и сглаживания |
| Залп на готовом release | {counts['salvo']} проверок клиента и настоящего Rust-сервера с финальными встроенными ресурсами |
| Встроенные ресурсы | Все {len(frozen)} файлов интерфейса и ресурсов побайтно совпадают в Linux, Windows и Android |
| Windows | PE x86_64, проверены импортируемые библиотеки и комплектный WebView2Loader.dll |
| Android | ARM64 APK {VERSION}, прежний сертификат, подписи v2/v3, sensorLandscape, SDK 26/36, выравнивание 16 KB |

В перечисленных успешных браузерных прогонах ошибок JavaScript нет. Отчёт залпа содержит SHA-256 того самого Linux release-бинарника, который находится в архиве. Прочие клиентские проверки прямо обозначены как управляемые состояния или изолированные производственные модули; они не выдаются за полноценные сетевые партии.

## Курсор Bibata

Использованы исходные SVG Bibata Modern и указателя руки из официального репозитория ful1e5/Bibata_Cursor. Геометрия путей сохранена; изменяются цвет тела, цвет обводки и размер. Обычная стрелка, указатель кнопок, предпросмотр профиля и союзные курсоры используют одну основу. Точка указания учитывается отдельно от внешнего прямоугольника SVG, поэтому форма не сдвигает выбранную клетку.

Встроенные файлы закреплены за commit `{bibata['commit']}`. Оригинальные SVG, полная GPL-3.0, сведения об авторе и контрольные суммы включены в исходники и игровые ресурсы. Сведения о происхождении находятся в THIRD_PARTY.md.

Стандартный цвет - `#61e5c4`, второй бирюзовый образец в палитре. Новые профили получают его по умолчанию. Существующий валидный сохранённый цвет не перезаписывается: в старом формате нельзя достоверно отличить вручную выбранный золотой от прежнего сохранённого значения по умолчанию. При выключенной галочке собственного цвета локальный указатель использует стандартный бирюзовый; союзники всегда видят применённый цвет владельца. Изменения черновика не публикуются до применения.

## Выбор и перемещение кораблей

Нажатие на строку корабля, уже стоящего на поле, только выбирает и подсвечивает его. Оно не создаёт переносимую модель и не начинает редактирование расположения. Для переноса такого корабля нужно захватить корпус на поле.

При захвате сохраняются номер палубы и смещение указателя внутри неё. Положение корпуса до и после нажатия совпадает; начало перетаскивания не переносит его центр или нос к курсору. Неразмещённый корабль из палитры появляется под указателем, как требуется для постановки нового корпуса.

Проверены допустимый перенос, плавный поворот R, возврат после недопустимого отпускания, выбор клавиатурой и сенсорный перенос. Расстановка и контроль её допустимости остаются серверными.

## Экономика многозарядного залпа

| Выстрелов | Общая цена |
| ---: | ---: |
| 2 | 3 |
| 3 | 4 |
| 4 | 5 |
| 6 | 7 |
| 20 | 21 |

Заказ содержит 2-20 разных целей. Цена равна N+1, каждое нажатие «+» добавляет один выстрел и одно очко к общей цене. При двух очках залп недоступен, при трёх уже доступны два выстрела. Лимит двух залпов за матч сохранён. Одиночное орудие остаётся бесплатным и работает по прежним правилам.

Сервер отклоняет одиночный многозарядный заказ и недопустимую оплату без изменения боезапаса, очереди, очков или клеток. Общий командный банк, резервирование, замена и отмена приказов используют ту же цену. При замене собственный резерв возвращается в доступный для этого участника бюджет.

Если во время общей серии союзник уже разрешил часть выбранных целей, они пропускаются и не оплачиваются. От валидного заказа на два и более выстрела может остаться одна фактическая цель: такой остаток выполняется за два очка, разница возвращается. Если целей не осталось, очки и заряд не расходуются. Это разрешение исходного корректного заказа; заказать залп из одной цели нельзя.

## Обновление и сохранения

Клиент требует сервер не старее 0.6.1 в ветке 0.6.x: сервер 0.6.0 использует прежнюю цену залпа. На VPS заменяется бинарник, а рабочая конфигурация и RATING_FILE сохраняются. Новых портов и изменения службы не требуется. APK подписан прежним сертификатом для обновления приложения.

Все музыкальные записи, звуковые эффекты, manifest аудио и audio.js побайтно совпадают с выпуском 0.6.0. Новых звуковых изменений нет. Анимационные сроки и музыкальные темы предыдущего выпуска сохранены.

## Область проверки

Windows EXE скомпилирован, Android APK собран и подписан. Запуск на физическом Windows-компьютере и установка на физический Android-телефон в этой среде не выполнялись. Проверка архитектуры, подписи и ресурсов не подменяет такую проверку. На VPS программа этой работой не развёртывалась.

Проверки расстановки и союзного указателя используют настоящие клиентские модули и реальные браузерные жесты на управляемых состояниях. Сетевая проверка залпа отдельно использует финальный release-сервер. Количество проверок не является количеством сыгранных людьми партий или нагрузочным тестом больших комнат.

Отчёты с суффиксами v060 и более ранними в исходниках являются историей предыдущих выпусков и не включаются в текущие результаты. Точные исходники текущих прогонов подтверждены начальными/конечными хешами либо хешем единственного файла профиля. Перед упаковкой проверяется, что бинарники не изменились после native-аудита.

## Контрольные суммы

| Артефакт | SHA-256 |
| --- | --- |
| Linux server | `{native['linux']['sha256']}` |
| Windows EXE | `{native['windows']['sha256']}` |
| Android APK | `{native['android']['apk_sha256']}` |
| cursors.js | `{frozen['cursors.js']['sha256']}` |

Машинные отчёты: validation-report.json и validation-*-v061.json. Видео не создавалось.
'''
(DOC/'VALIDATION.md').write_text(text)
OUT.mkdir(exist_ok=True);(OUT/'ABYSS-FLEET-Validation-RU.md').write_text(text)
print(json.dumps({'version':VERSION,'rust':rust['passed'],'checks':counts,'resources':len(frozen)},ensure_ascii=False))

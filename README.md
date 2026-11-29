# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/dahlb/ha_hatch/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                                             |    Stmts |     Miss |   Branch |   BrPart |   Cover |   Missing |
|----------------------------------------------------------------- | -------: | -------: | -------: | -------: | ------: | --------: |
| custom\_components/ha\_hatch/\_\_init\_\_.py                     |       52 |        1 |       10 |        3 |     94% |52-\>55, 93-\>86, 102, 109-\>112 |
| custom\_components/ha\_hatch/alarm.py                            |      175 |       22 |       94 |       16 |     84% |52, 94, 110-114, 133, 149, 188, 190, 227, 233, 254-255, 263, 273, 277, 289, 321, 325, 329 |
| custom\_components/ha\_hatch/binary\_sensor.py                   |       28 |        1 |        2 |        1 |     93% |        62 |
| custom\_components/ha\_hatch/commands.py                         |       41 |        0 |        2 |        0 |    100% |           |
| custom\_components/ha\_hatch/config\_flow.py                     |       82 |        0 |       14 |        0 |    100% |           |
| custom\_components/ha\_hatch/const.py                            |       10 |        0 |        0 |        0 |    100% |           |
| custom\_components/ha\_hatch/custom\_sounds.py                   |       82 |        0 |       26 |        0 |    100% |           |
| custom\_components/ha\_hatch/diagnostics.py                      |       36 |        0 |        8 |        1 |     98% |   67-\>74 |
| custom\_components/ha\_hatch/favorite\_slots.py                  |       77 |        0 |       24 |        1 |     99% | 235-\>223 |
| custom\_components/ha\_hatch/favorites.py                        |        9 |        0 |        2 |        0 |    100% |           |
| custom\_components/ha\_hatch/hatch\_data\_update\_coordinator.py |      240 |        4 |       58 |        3 |     98% |171, 208, 314, 317, 543-\>exit |
| custom\_components/ha\_hatch/hatch\_entity.py                    |       31 |        0 |        2 |        0 |    100% |           |
| custom\_components/ha\_hatch/light.py                            |       33 |        0 |       10 |        0 |    100% |           |
| custom\_components/ha\_hatch/light\_rest\_entity.py              |       41 |        0 |        4 |        0 |    100% |           |
| custom\_components/ha\_hatch/light\_restoreiot\_entity.py        |       50 |        0 |        6 |        1 |     98% |   85-\>92 |
| custom\_components/ha\_hatch/light\_riot\_clock\_entity.py       |       64 |        4 |       14 |        2 |     92% |31-32, 50, 88 |
| custom\_components/ha\_hatch/light\_riot\_entity.py              |       47 |        0 |        8 |        1 |     98% |   75-\>77 |
| custom\_components/ha\_hatch/media\_player.py                    |       26 |        0 |        4 |        0 |    100% |           |
| custom\_components/ha\_hatch/media\_rest\_entity.py              |       69 |        1 |       14 |        2 |     96% |129, 139-\>exit |
| custom\_components/ha\_hatch/media\_riot\_entity.py              |      117 |        4 |       32 |        4 |     95% |121, 171, 178-179, 207-\>217, 213-\>217 |
| custom\_components/ha\_hatch/number.py                           |       52 |        2 |        4 |        0 |     96% |   75, 107 |
| custom\_components/ha\_hatch/restore\_alarm\_slots.py            |       80 |        1 |       24 |        1 |     98% |       265 |
| custom\_components/ha\_hatch/restore\_entities.py                |      381 |        3 |       50 |        5 |     98% |192-\>194, 194-\>exit, 662-663, 671-\>673, 685, 922-\>921 |
| custom\_components/ha\_hatch/riot\_tracks.py                     |       18 |        0 |        6 |        0 |    100% |           |
| custom\_components/ha\_hatch/scene.py                            |       96 |        0 |       30 |        0 |    100% |           |
| custom\_components/ha\_hatch/select.py                           |       45 |        0 |        8 |        0 |    100% |           |
| custom\_components/ha\_hatch/sensor.py                           |      115 |       15 |       34 |        7 |     81% |78-\>82, 92-93, 106-107, 174, 177-179, 185, 219-223, 235 |
| custom\_components/ha\_hatch/services.py                         |       87 |       14 |       36 |        8 |     79% |33, 51-52, 61, 103-\>96, 108-116, 126, 147-149, 163, 174 |
| custom\_components/ha\_hatch/switch.py                           |      142 |       14 |       30 |        4 |     87% |88-\>92, 101-102, 115-116, 161, 166, 197, 262-266, 278, 289 |
| custom\_components/ha\_hatch/time.py                             |      119 |       11 |       26 |        3 |     88% |123-\>127, 137-138, 151-152, 238-242, 262-263 |
| **TOTAL**                                                        | **2445** |   **97** |  **582** |   **63** | **94%** |           |


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/dahlb/ha_hatch/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/dahlb/ha_hatch/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/dahlb/ha_hatch/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/dahlb/ha_hatch/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2Fdahlb%2Fha_hatch%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/dahlb/ha_hatch/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.
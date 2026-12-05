# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/dahlb/ha_hatch/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                                             |    Stmts |     Miss |   Branch |   BrPart |   Cover |   Missing |
|----------------------------------------------------------------- | -------: | -------: | -------: | -------: | ------: | --------: |
| custom\_components/ha\_hatch/\_\_init\_\_.py                     |       76 |        1 |       18 |        3 |     96% |66-\>69, 153-\>146, 162, 169-\>172 |
| custom\_components/ha\_hatch/alarm.py                            |      175 |        0 |       94 |        0 |    100% |           |
| custom\_components/ha\_hatch/binary\_sensor.py                   |       22 |        0 |        0 |        0 |    100% |           |
| custom\_components/ha\_hatch/commands.py                         |       41 |        0 |        2 |        0 |    100% |           |
| custom\_components/ha\_hatch/config\_flow.py                     |       82 |        0 |       14 |        0 |    100% |           |
| custom\_components/ha\_hatch/const.py                            |       10 |        0 |        0 |        0 |    100% |           |
| custom\_components/ha\_hatch/custom\_sounds.py                   |       82 |        0 |       26 |        0 |    100% |           |
| custom\_components/ha\_hatch/diagnostics.py                      |       36 |        0 |        8 |        1 |     98% |   67-\>74 |
| custom\_components/ha\_hatch/favorite\_slots.py                  |       77 |        0 |       24 |        1 |     99% | 235-\>223 |
| custom\_components/ha\_hatch/favorites.py                        |        9 |        0 |        2 |        0 |    100% |           |
| custom\_components/ha\_hatch/hatch\_data\_update\_coordinator.py |      244 |        4 |       58 |        3 |     98% |174, 211, 321, 324, 574-\>exit |
| custom\_components/ha\_hatch/hatch\_entity.py                    |       58 |        0 |       10 |        0 |    100% |           |
| custom\_components/ha\_hatch/light.py                            |       35 |        0 |        8 |        0 |    100% |           |
| custom\_components/ha\_hatch/light\_rest\_entity.py              |       41 |        0 |        4 |        0 |    100% |           |
| custom\_components/ha\_hatch/light\_restoreiot\_entity.py        |       56 |        1 |        8 |        1 |     97% |        67 |
| custom\_components/ha\_hatch/light\_riot\_clock\_entity.py       |       63 |        0 |       14 |        0 |    100% |           |
| custom\_components/ha\_hatch/light\_riot\_entity.py              |       53 |        0 |       10 |        0 |    100% |           |
| custom\_components/ha\_hatch/media\_player.py                    |       25 |        0 |        4 |        0 |    100% |           |
| custom\_components/ha\_hatch/media\_rest\_entity.py              |       66 |        1 |       14 |        2 |     96% |124, 134-\>exit |
| custom\_components/ha\_hatch/media\_riot\_entity.py              |      117 |        4 |       32 |        4 |     95% |121, 171, 178-179, 207-\>217, 213-\>217 |
| custom\_components/ha\_hatch/number.py                           |       51 |        2 |        2 |        0 |     96% |   77, 108 |
| custom\_components/ha\_hatch/restore\_alarm\_slots.py            |       80 |        1 |       24 |        1 |     98% |       265 |
| custom\_components/ha\_hatch/restore\_entities.py                |      370 |        3 |       48 |        5 |     98% |207-\>209, 209-\>exit, 668-669, 677-\>679, 691, 927-\>926 |
| custom\_components/ha\_hatch/riot\_tracks.py                     |       18 |        0 |        6 |        0 |    100% |           |
| custom\_components/ha\_hatch/scene.py                            |       95 |        1 |       30 |        1 |     98% |       147 |
| custom\_components/ha\_hatch/select.py                           |       45 |        0 |        8 |        0 |    100% |           |
| custom\_components/ha\_hatch/sensor.py                           |      106 |        1 |       24 |        3 |     97% |81-\>85, 220-\>exit, 233 |
| custom\_components/ha\_hatch/services.py                         |       87 |        3 |       36 |        4 |     94% |108-\>101, 131, 158, 189 |
| custom\_components/ha\_hatch/switch.py                           |      141 |        1 |       28 |        3 |     98% |90-\>94, 264-\>exit, 277 |
| custom\_components/ha\_hatch/time.py                             |      116 |        0 |       22 |        2 |     99% |121-\>125, 237-\>exit |
| **TOTAL**                                                        | **2477** |   **23** |  **578** |   **34** | **98%** |           |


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
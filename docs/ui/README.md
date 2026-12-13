# Discovery redesign

Chrome screenshots from the local Berkeley preview. No location permission or synthetic listings were used for these captures.

| View | Before | After |
| --- | --- | --- |
| 1440px light | [Original](before-light-1440.png) | [Redesign](after-light-1440.png) |
| 1440px dark | [Original](before-dark-1440.png) | [Redesign](after-dark-1440.png) |
| 820px light | [Original](before-light-820.png) | [Redesign](after-light-820.png) |
| 820px dark | [Original](before-dark-820.png) | [Redesign](after-dark-820.png) |
| 390px light | [Original](before-light-390.png) | [Redesign](after-light-390.png) |
| 390px dark | [Original](before-dark-390.png) | [Redesign](after-dark-390.png) |

Run `python frontend/check_discovery.py http://127.0.0.1:15191` with Playwright and Chrome against a populated, fresh local preview. It simulates network failure, denied permission and a Berkeley position in the browser only. The production bundle smoke test also covers keyboard dialog dismissal, navigation, filters and the contribution flow.

The API exposes check times, not discovery times. Recent menus use checks within seven days. Cards use decorative category illustrations when no item-specific HTTPS photo exists. The layout switches to bottom navigation at 900px and compact filters at 650px.


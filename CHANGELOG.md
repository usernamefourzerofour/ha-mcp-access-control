# Changelog

Each version here is a [release](https://github.com/usernamefourzerofour/ha-mcp-access-control/releases). The numbers follow [semantic versioning](https://semver.org): before 1.0.0, a new middle number can change how something works.

## 0.8.0

- **Helpers** have their own line on the page. *Read and write* lets an AI change their value, and create and edit them: toggles, numbers, texts, dropdowns, dates, buttons, counters, timers and schedules. It cannot delete them, and you can undo what it created or edited.
- After the update, users who could see *Sensors and everything else* can still see helpers. Nobody can change them until you choose it.

## 0.7.0

- *Read and write* to automations, scripts and scenes now also lets an AI create and edit them, not only run them. It cannot delete them. The page lists what an AI changed, and you can undo it.
- **After the update, users with *Read and write* to automations have *Read only*.** The choice now gives more than it did, so choose it again for those who should have it. An AI that can write automations can get around the other choices on the page.

## 0.6.0

- Choose how long an AI has access to an area or to the tools of another integration, from 15 minutes to 30 days, and whether it is hidden or read only afterwards. Access still has no time limit unless you set one.

## 0.5.0

The first public release.

- Added an icon, a license and a security policy.

## 0.4.1

- The page always shows at the top which sets of tools are also selected in the options of the MCP server, where the access chosen here has no effect.

## 0.4.0

- **Show tools** lists the tools of another integration, and lets you choose them one by one for each user. A tool that an update adds later stays hidden until you choose it.

## 0.3.1

- Fixed: an AI could not find the tools of an integration that was also selected directly in the MCP server, because Home Assistant renamed them.

## 0.3.0

- Set access to the tools that other integrations offer, for each user.

## 0.2.0

- Allow single actions of any integration by name, for each user.

## 0.1.0

- Choose for each user what an AI may see and do, area by area. Everything is hidden from the start.

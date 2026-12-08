# PDFify - Auto Post System (Facebook + Instagram)

Har roz 4 PM par ek tool ka HD card (title, tag, description, steps, link - sab English mein) apne aap post hota hai:
- **Facebook Page:** card post, caption mein clickable link
- **Instagram:** feed post (4:5) + **Story** (9:16, alag design)

30 din ka plan: Merge PDF, Word to PDF, PDF to PNG, JPG to PDF, PDF to Word ... HTML to PDF. Phir baqi 13 tools aur naye captions ke saath dobara.

## Link / button ke baare mein
- Facebook/Instagram API photo post par clickable button nahi lagane deti. Card ki image par **TRY NOW** button aur `pdfify.online/tool-name` likha hota hai.
- Facebook caption ka link clickable hai. Instagram caption ka link clickable nahi hota, is liye **Instagram bio mein `https://pdfify.online/tools/` lagayein**. Post aur story "Link in bio" kehti hain.
- Story par link sticker API se nahi lag sakta (Instagram ki limit).

## Setup (aap ka slow internet sirf setup ke waqt kaam aata hai; roz ki posting GitHub ke servers par hoti hai)

### 1. Instagram ko Facebook Page se jorna
1. Instagram account **Professional** (Business/Creator) hona chahiye: Instagram -> Settings -> Account type -> Switch to professional.
2. Facebook Page -> Settings -> Linked accounts -> Instagram -> Connect.
3. **Instagram ka password kisi ko na dein.** Script ko sirf Page token chahiye.

### 2. Page ID aur Page Token
1. developers.facebook.com par app banayein (Business type), page ke admin account se.
2. Graph API Explorer mein User token banayein in permissions ke saath:
   `pages_manage_posts`, `pages_read_engagement`, `pages_show_list`, `instagram_basic`, `instagram_content_publish`
3. `me/accounts` call karein: jawab mein PDFify page ka `id` (= Page ID) aur `access_token` (= Page Token).
4. Behtar: pehle User token ko long-lived banayein, phir `me/accounts` se Page token lein; ye aam tor par expire nahi hota.

(Meta ke menus badalte rehte hain. Instagram publishing ke liye kabhi extra app access maangi ja sakti hai; error aaye to Actions ka log dekhein.)

### 3. GitHub Secrets
Repo -> Settings -> Secrets and variables -> Actions -> New repository secret:
- `FB_PAGE_ID` = page ka numeric ID
- `FB_PAGE_TOKEN` = page access token

**Token kisi ko na dein, chat ya code mein na likhein.**

### 4. Test
Actions -> "PDFify daily post" -> Run workflow:
1. Pehle `dry_run` tick: cards aur captions ban jate hain, post nahi hota ("card" artifact mein download karke dekh lein).
2. Phir `day = 1` likh kar chalayein: Day 1 (Merge PDF) Facebook + Instagram post + story par chala jayega.

Us ke baad har roz 4 PM par khud. `post_log.csv` mein har jagah ka record (ok/failed) banta hai; ek jagah fail ho to baqi phir bhi post hoti hain.

## Waqt (4 PM)
GitHub UTC mein chalta hai. `.github/workflows/daily-post.yml` ki `cron` line badlein:

| Mulk | 4 PM | cron |
|---|---|---|
| Pakistan (UTC+5) | 11:00 UTC | `0 11 * * *` (abhi yahi) |
| Oman / UAE (UTC+4) | 12:00 UTC | `0 12 * * *` |
| India (UTC+5:30) | 10:30 UTC | `30 10 * * *` |
| Saudi (UTC+3) | 13:00 UTC | `0 13 * * *` |

`config.json` mein `timezone` aur `start_date` bhi set karein. GitHub schedule kabhi 5-20 minute late ho sakta hai.

## Offline method
```bash
pip install -r requirements.txt
python generate_cards.py --batch 30
```
`out/` mein 30 cards, `captions.txt` aur `schedule.csv` banta hai; Meta Business Suite se schedule kar dein.

## Tools badalna
`tools.json` mein tool upar/neeche karein ya naya block add karein (`slug` = site ka URL). Instagram ya story band karni ho to `config.json` mein `instagram_feed` / `instagram_story` ko `false` kar dein.

## Masail
- **Post nahi hui:** Actions run ka log dekhein. Aam wajah: token expire/galat, permissions kam, Instagram Page se linked nahi.
- **Dobara post na ho:** us din ka "ok" record `post_log.csv` mein ho to script skip karti hai (`--force` se dobara).

---
name: daily-paper
description: Make and print a four-page newspaper from the user's own sources (newsletters, blogs, YouTube channels, GitHub repos) plus the best links found on forums and social media (Reddit, Hacker News, Lobsters, Mastodon). Use when the user asks for their daily paper, morning paper or front page, and when the 6 AM scheduled run calls it.
---
# Daily paper
Turn the sources listed in sources.txt (in this skill's folder) into a FOUR-page printed paper (two sheets, both sides) the user can read with coffee in about eight minutes. The user reads only a fifth to a third of it fully and may share it with other people, so it needs variety across sections, and every story must say in one line why it is worth reading.
## 1. Fetch (last 7 days, nothing printed before)
Read sources.txt. Each line is one source; the "# Section:" heading above it is its section. Lines starting with # are notes. A line ending in "brief" only feeds "Also worth a click", never a story.
- Keep items from the last 7 days whose link is not in ~/daily-paper/seen.txt (one link per line; create it if missing). A strong post from four days ago beats a thin one from this morning.
- A source that fails is skipped and named in the report. One dead source never stops the paper.
### 1a. Sources (their posts can be stories)
- rss: run curl -sL "<url>" and read the items (RSS item or Atom entry): title, link, date, summary, and an image (enclosure, media:content, media:thumbnail, or the first img in the content).
- github: run curl -sL "https://github.com/<owner/repo>/releases.atom" and read it the same way.
- youtube: channel RSS feeds no longer work. Run curl -sL "<channel url>/videos" -A "Mozilla/5.0" and take the first 5 videos: the "videoId" and the title that follows it in the page's ytInitialData (title.runs[0].text or "content"). YouTube has no dates: keep its newest 2 not in seen.txt. Photo: https://i.ytimg.com/vi/<id>/hqdefault.jpg. Link: https://www.youtube.com/watch?v=<id>.
### 1b. Discovery (forums and social media: they point at stories)
A forum post is a lead, not a story. Follow it:
- reddit <sub> [n]: reddit.com rate-limits (429) and old.reddit.com returns a login page, so read it through the redlib mirror safereddit.com, falling back to redlib.privacyredirect.com (same paths) when the first is down or rate-limited. It sits behind an Anubis proof-of-work wall that ~/.claude/scripts/rl.py solves: python3 -I ~/.claude/scripts/rl.py "https://safereddit.com/r/<sub>/top?t=week" <outfile>. In the HTML each post has <h2 class="post_title"> (the <a> without class="post_flair" holds the title and permalink), <div class="post_score" title="<score>">, a post_comments link titled "<N> comments", and a post_body preview with any outside link. Take the top n posts (default 5). The mirror shares one Reddit quota with all its users: a page saying "Reddit rate limit exceeded" means wait for the reset it names or move on. Open as few threads as possible (only finalists for "From the forums"). If a subreddit cannot be read, skip it and name it in the report.
- hn <search words>: curl -sL "https://hn.algolia.com/api/v1/search?query=<words, url-encoded>&tags=story&numericFilters=points%3E50%2Ccreated_at_i%3E<unix time 7 days ago>" (the >, and , must stay encoded or the API returns an error page) and read hits: title, url, points, num_comments, objectID (thread: https://news.ycombinator.com/item?id=<objectID>).
- forum <feed url>: read it like rss (Lobsters, Discourse, Mastodon tags, hnrss).
For each lead:
- If it links to an article, open the article and judge the article. If it is kept, the article is the story and the forum is credited next to the source ("discussed on r/rails, Lobsters"). An article that shows up in more than one place ranks higher.
- If the post itself is the content (a question, an experience report, a write-up in the post), open the thread and read the post and top comments (for Reddit: python3 -I ~/.claude/scripts/rl.py "https://safereddit.com<permalink>" <outfile>, then python3 -I ~/.claude/scripts/cx.py <outfile> 20 prints the title and comments scoring 20 or more). Keep it only for the "From the forums" box, and only if the post or a top comment carries real experience: what someone did, what broke, numbers. Drop polls, rants, career questions, "what do you think of X", and posts whose value is all in the title.
## 2. Choose
First collect the user's votes from the swiper (step 4b). For each ~/Downloads/daily-paper-votes-*.json, append each vote in it as one JSON line to ~/daily-paper/votes.jsonl, then delete the downloaded file. Read the last 60 days of votes.jsonl. Yes votes show the topics, sources and kinds of story the user wants: rank similar items up. No votes show what to rank down. The strongest signal is where a vote disagrees with your rank: a yes on a low rank or a cut item, a no on a high rank or a paper story. Votes move ranks inside the rules below; they never change the section quotas or the rule against invented facts.

Then number every item in the pool by your ranking (1 = best), before quotas cut anything. Step 4b needs these ranks.

Keep 12 to 14 stories plus 2 or 3 forum threads (fewer only on a thin week; never pad with filler):
- Section quotas: at least 2 stories each from Rails & Ruby, Databases & systems, Engineering practice, and AI for working engineers when that many good ones exist, and exactly 1 Wildcard story (the best thing outside the usual topics, which makes the paper worth sharing). No section may take more than 5.
- At most 2 stories from any one source or forum.
- Rank by depth first: a write-up of what a team actually did, with results, numbers or lessons, beats news; news beats announcements. Launches and big releases still count when they change how the reader works.
- The same news from two sources becomes one story that names both.
- Drop ads, sponsor posts, roundup filler, giveaways, tiny patch releases with no user-facing change, and changelog entries (those go in "Also worth a click" at most).
- Drop cliché AI posts: vibe-coding demos and "I built X in a weekend with AI". New models, new kinds of models, leaderboard races and prompt tricks are fair game; rank them like any other story. Also keep AI stories about real software engineering: agents on real codebases, evals, code review, testing, reliability, cost.
- If a summary is empty or too thin to explain the story, open its link and read it first.
- Never invent facts, numbers or quotes. Write only what the items or the pages you opened say.
## 3. Photos
- Both leads (page 1 and page 3) must have a photo. Prefer leads that have one.
- For any kept story without an image, get its page's preview photo: curl -sL "<link>" -A "Mozilla/5.0" and take the content of meta property="og:image". Skip generic images (a site's logo card, a GitHub avatar). If there is none, that story runs without a photo.
## 4. Write the paper
One self-contained HTML file at ~/daily-paper/YYYY-MM-DD.html (make the folder):
- Start from paper-template.html in this skill's folder: copy its <head> and CSS unchanged, and replace only the content. It is the approved layout (Swiss grid with old-newspaper type); do not restyle it.
- US Letter, portrait, exactly FOUR pages: each page is a <section class="page"> (10.2in tall, overflow hidden), so check that nothing is cut off at the bottom of any page.
- Type: UnifrakturMaguntia for the paper's name only; Old Standard TT for everything else. Headlines are regular weight, never bold. Photos are grayscale.
- Grid: 12 columns. Columns 1-2 are the left rail and hold only the red section name. Stories sit in columns 3-7 and 8-12, two per row, grouped by section. A story alone in its row uses columns 3-8 and leaves the right side empty. White space is part of the design: do not fill empty areas.
- Page 1: masthead (paper's name, default "The Main Branch Journal", the full date, and "N stories, about 8 minutes of reading", N = every story including both leads, counted after you write it), the lead story (photo in columns 1-7, headline about 30pt in columns 8-12, a 70-90 word summary in columns 3-8 with a drop cap), then one section of 2 stories.
- Pages 2-4: a running head (paper name, date, page number). Page 3 opens with the second lead (the best story from a different section than the first lead, 60-80 words). Fill the pages with the remaining sections; the Wildcard runs last among the stories.
- Every story: a headline (about 16pt); under it one italic line, at most 15 words, saying why it is worth reading (what the reader learns or can use, not a repeat of the headline); 30-50 words; a photo when there is one; the source name in small caps (plus where it was discussed, if anywhere).
- "From the forums" on page 4: 2 or 3 threads in three columns, each a one-line title, one or two sentences on what the thread teaches, and its link.
- "Also worth a click" at the bottom of page 4: 3 to 5 one-line items you cut for space or that came from "brief" sources.
- Use curly quotes and apostrophes, and a non-breaking space between a number and its unit (46&nbsp;ms).
- Every story ends with a short typed link (domain and path, no tracking parameters).
## 4b. Write the swiper
The swiper teaches you what the user wants. It shows paper stories and cut items alike, and the user votes yes or no on each.
- Pick up to 30 cards: every story and forum thread in the paper, then the best cut items, then up to 5 random items from the bottom of the pool. Skip links already in votes.jsonl.
- Write ~/daily-paper/YYYY-MM-DD-pool.json: {"date": "YYYY-MM-DD", "cards": [...]}. Each card is {"link", "title", "section", "source", "rank", "in_paper", "what"}. "in_paper" is true for paper stories and forum threads.
- "what" is the idea of the item in ASD-STE100 Simplified Technical English: one sentence, at most 12 words, active voice, present tense, simple common words, one idea, no idioms, no adjectives that sell. It says what the item gives the reader, not its headline. Example: "A team moves 2 TB to Postgres 17 with 4 minutes of downtime."
- Make ~/daily-paper/YYYY-MM-DD-swipe.html from this skill's swipe.html: python3 -I -c 'import sys;t=open(sys.argv[1]).read();d=open(sys.argv[2]).read().replace("</","<\\/");open(sys.argv[3],"w").write(t.replace("__POOL__",d))' <this skill's folder>/swipe.html <pool.json> <swipe.html>
## 5. Print
Make the PDF next to the HTML, then print it:
- If Google Chrome, Edge, Brave or Chromium is installed, run it headless: <browser> --headless=new --no-pdf-header-footer --virtual-time-budget=8000 --print-to-pdf=<pdf> file://<html>
- Otherwise on a Mac: swift <this skill's folder>/html2pdf.swift <html> <pdf> (it uses the Mac's own Safari engine, puts each section.page on its own sheet and shrinks it to fit).
- Check the page count: swift <this skill's folder>/html2pdf.swift --pages <pdf> (on Linux: pdfinfo <pdf>). If it is more than 4, shorten the summaries or move a story, and make it again. Take a screenshot (<browser> --headless=new --hide-scrollbars --window-size=760,4200 --screenshot=<png> file://<html>) and look at it: no page may cut off text at its bottom, and no page may be mostly empty.
- Append the link of every story, forum thread and "Also worth a click" item to ~/daily-paper/seen.txt.
- Print: lp -o media=Letter -o fit-to-page -o sides=two-sided-long-edge <pdf> (the default printer; lpstat -p lists the others). If the user said not to print, skip this step.
## 6. Report
Three lines: how many stories and forum threads made the paper, which sources failed, and the PDF path; then how many votes you read from the swiper and the swiper path.
## Adding a source
When the user names a new source, add one line to sources.txt under the right "# Section:" heading:
- rss <feed url> for blogs and newsletters (Substack and Beehiiv: <their url>/feed; Ghost: <their url>/rss)
- youtube <channel url>, for example youtube https://www.youtube.com/@AnthropicAI
- github <owner/repo> for that repo's releases
- reddit <subreddit> [n], hn <search words>, or forum <feed url> (Lobsters tag feed, Discourse latest.rss, Mastodon tag feed like https://ruby.social/tags/rails.rss, Bluesky person https://bsky.app/profile/<handle>/rss). X has no feed without a login; it cannot be a source.

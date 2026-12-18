# AI usage

## Tools I used

- **Claude (Claude Code, in a Claude project, model Claude Opus 5.5).** One chat for the whole
  take-home: reading the brief and data, data checks, the score and back-tests, the FastAPI +
  React + Postgres app, tests, screenshots, README and these documents. I gave the instructions
  and decisions, Claude wrote the code and ran it in its own environment, and I tested each zip
  myself (Docker and the Windows run on my laptop).
- No other AI tools.

## My 5 most important prompts and what came back

My prompts are copied exactly. All 14 are listed in order at the end.

1. **Start with analysis, no code** (prompt 1: "Don't code yet. Read START_HERE and all the
   data, then tell me what they want, what's wrong with the data (with example rows), and 2–3
   ways to define the score. ... Start with a simple baseline, add one idea at a time, and show
   me if it helped.")
   Came back: a write-up of the brief, 15 data problems with example rows, three score options
   (A: trust promises, B: expected from supplier history, C: buckets) and the main delay causes.
   This set the way of working for the rest of the chat: baseline first, then one idea at a time.

2. **The stuck PO question** (prompt 5: "i looked at CH-60-BB in november. all three versions
   say 786 but 0 got built. ... is the score assuming an overdue PO will come any day now? ...
   can you use a daily chance, like if a PO is already this old, what is the chance it comes
   today?")
   Came back: version H, a daily arrival chance learned from all POs including open ones.
   CH-60-BB went to 173 units (actual 0), and the product error became the best so far. But the
   month went from too high to too low (November 45.2% vs 52.8%).

3. **Test more dates and don't tune** (prompt 6: "two months is too little to judge. also test
   from 15 oct, 15 nov and 1 dec ... don't tune anything to match.")
   Came back: the 5-date table. F was inside its range 3 of 5 times and 5.4 points low on
   average. Those numbers are now on the "Can we trust this?" page.

4. **Realistic chase timing** (prompt 9: "it says approving PO-5247 and PO-4800 gains 720
   units, but the code treats the parts as usable today. after approval the supplier still has
   to deliver.")
   Came back: approve, chase and new-PO jobs now use the usual waits from history (chase =
   7 days, written on screen). Approving PO-5247 for SO-170 went from +720 (together with
   PO-4800) to +163 on its own.

5. **Speed with the same results** (prompt 11: "make the calculation itself much faster, the
   results must stay the same. check the numbers before and after.")
   Came back: the site opens at once with a progress page. December's calculation went from
   164 s to 30 s. Every number of all four months was compared with the saved numbers from
   before the change, and all were identical.

## One time the AI was wrong, and how I caught it

In its first report Claude called the repeated rows in production_actuals duplicates and said
they made November look 20% better. I checked SO-144, CH-75-AB in the sheet: all its rows add up
to 1,200, the same as the plan, and only 950 without the repeats. I asked it to check every order
and the stock records. It found that the stock drops match the builds for 168 of 168 order-part
pairs only when the rows are kept. The rows are real batches. The numbers changed from 46% to
49% (October) and 54% (November) built by month end, and the "20% better" claim was dropped.

Other times I caught it:
- The chase list counted parts as usable on the day a PO is approved (prompts 8 and 9).
- The trust page said stuck POs are released together, which was tested and not proven
  (prompt 10).
- G for November showed 66.7% in one place and 63.5% in another, from different settings
  (prompt 7). Now one setting is used everywhere.
- The README said the app opens in about 2 minutes; on my laptop it took about 9 (prompt 11).

## Roughly how much was AI-written vs written or heavily edited by me

Claude wrote all of the code and the first drafts of the documents. I wrote no code myself.
My part was the direction and the checking: the 14 prompts below, every modelling decision
(units as the headline, oldest plan line first, approval as a gate, a daily chance for stuck
POs, freezing F), checking numbers against the CSVs, and testing every zip on my laptop.

## What I would prompt differently next time

- Give the speed target and my machine from the start. The first version took over 3 minutes to
  open, and later 9 minutes on my laptop in Docker. Two rounds of fixes came from that.
- Ask from the first prompt for "one setting for every number" and "test a claim before writing
  it". Both had to be fixed later (G 66.7% vs 63.5%, and the "released together" claim).
- Ask for screenshots at a small window size and on a normal laptop screen before I click
  through it myself.

## All my prompts, in order, copied exactly

**1.**
> This is my Destila take-home (Full-stack track, due Sunday 20 Dec, 11:59 PM). Don't code yet. Read START_HERE and all the data, then tell me what they want, what's wrong with the data (with example rows), and 2–3 ways to define the score.
>
> I'm leaning towards this: the main score is how much of the month's plan gets built by month end, with "built on the planned day" shown smaller beside it. The CEO needs the first and the planner needs the second. Challenge this if the data disagrees. Also check what delays builds most: late suppliers, our own late POs and approvals, one missing part blocking a product, or short and rejected parts.
>
> Ask me before big decisions. Start with a simple baseline, add one idea at a time, and show me if it helped. The back-test can only use data from before 1 November. Use FastAPI, React and Postgres, and explain things simply, because I'll have to defend this in an interview.

**2.**
> I don't think the repeated build rows are duplicates. I checked SO-144, CH-75-AB in the sheet: all the rows add up to 1,200, the same as the plan. Without the repeats it's only 950. It looks like late batches were built together on one day.
>
> Check this for every order and against the stock records. If it holds, put those rows back and redo the 46%, 33% and 20% numbers.
>
> For the main score, use units, not rupees, and show the rupee value at risk beside it. SO-128 has 800 planned units with no price, so a rupee score would hide them. Tell me if you disagree.
>
> Then list all 15 data problems with example rows and how you'll handle each. Don't build until I say okay.

**3.**
> Yes to all three: B as the goal with C's buckets on screen, leftovers shown separately, and the plan frozen on day 1.
> Fix or explain these first:
>
> 1. SO-128, CH-75-AB: October planned 400, November planned 600, and 800 were built in November. Oldest first, November should get 400, not 600. Recheck the 54%.
> 2. Planned-day was 33% before and is now 38–39%. Which is right, and how is it counted?
> 3. Test "the clock starts at approval". For POs that waited over 14 days, how soon after approval did parts arrive? If it's almost immediately, use approval as a gate, not the start.
> 4. Does the 68% late figure include parts that haven't arrived?
>
> Two rules for B: a product needs all its parts together, so don't just use the weakest part's chance. And `qty_received` and PO `status` show today's values, so rebuild them from dates for the back-test.
> Then build only the data layer, baseline A and the back-test. Show me the results before adding any ideas or screens.

**4.**
> yes go ahead. add the supplier lead times first, then the approval gate, one at a time. show me before and after for each one
>
> learn the lead times only from data before that date. test on both october and november, and don't adjust anything just to match 52.8%
>
> also show how wrong it is for each product, not only the month total, because too high and too low can cancel out. and give a range with the score, not just one number
>
> one question: does score A already stop at the ordered quantity for the 80% POs? if yes, don't count that as a new improvement later
>
> docker is not tested yet, so also give me a simple way to run it without docker. stop after this and show me the results

**5.**
> do gap 2 first, together with the stuck POs, i think they are the same problem. then POs raised after the 1st, then the ranges last
>
> i looked at CH-60-BB in november. all three versions say 786 but 0 got built. SO-126 is waiting for PO-4217, approved on 17 august and still not received. is the score assuming an overdue PO will come any day now?
>
> don't learn only from POs that arrived, count the ones still open also. can you use a daily chance, like if a PO is already this old, what is the chance it comes today? so a very old PO should not look like it's about to arrive
>
> same before and after table for both months, with the per product error. also i'm on windows, so give me one python command instead of sh run_local.sh

**6.**
> yes go ahead with the POs raised after the 1st. show before and after like last time
>
> then fix the range. october's real number is outside 31 to 40, so it's too narrow. i think a few big orders can move the whole month, check if that's the reason. show me which orders had the biggest gap in both months
>
> two months is too little to judge. also test from 15 oct, 15 nov and 1 dec (only up to 14 dec). for each date show G and H, the month error, the product error, and if the real number was inside the range
>
> don't tune anything to match. after this we freeze the score and start the screens

**7.**
> yes freeze F. two small things first
>
> you said parts for a stuck order arrive together. did you test it or is it a guess? compare how often all the missing parts of an order really arrived with what the model expected. also test if parts come faster near the build date. if there is no proof, write it as "not proven" and put both in the tried and dropped list
>
> G for november was 66.7% before and now 63.5%, why? use one number everywhere
>
> then start the screens, but only the month screen first. on top one sentence like "we expect to build X% of december's plan by 31 dec", then the range, units built, still expected and will miss, and rupees at risk. below that each day as a bar, and the top 3 things to chase with the owner name
>
> simple words, big text, readable on a projector. every number must come from the same place so they always match. show me a screenshot before making the next screen
>
> also give me the code as a zip now so i can test docker on my laptop

**8.**
> the month screen is clear, i like it. two fixes before the next screen
>
> the page took more than 3 minutes to load. make it open in 2 to 3 seconds, calculate once and save the result. what-if should recalculate only the order that changed
>
> the chase list number looks too high. SO-170 also needs glass from PO-4800 which is not approved, so approving PO-5247 alone won't give 845 units. rank by how many units we really gain if that one action is done today, and if two things are needed together show them as one item. SO-128 is a plan mistake, so show it separately
>
> then build the drill down: month, day, order, product, parts, PO, supplier. same numbers everywhere
>
> you can use my laptop if you need to. work only inside the destila-fullstack folder in Downloads, copy the data folder there, and test docker and the windows run. don't delete or change anything else and don't email or share anything. if you can't run docker yourself, give me the one command
>
> send a screenshot and the new zip when done

**9.**
> speed is good now and the drill down is clear
>
> the chase list is still too high. it says approving PO-5247 and PO-4800 gains 720 units, but the code treats the parts as usable today. after approval the supplier still has to deliver. so for approve, use the normal waiting time after approval. for a new PO, use the normal time for a new PO. for chasing a supplier, assume the parts come in 7 days and write that on the screen. do the same for the what-if button and rank the list again
>
> the top 3 are hard to read, each one is 3 jobs joined together. show the order and units gained as the title, then each job on its own line with one owner, the most important job first
>
> then build two screens. what-if, where i pick a part or PO and a date and see the score before and after. and a "can we trust this" page with the back-test, where we were wrong, and that the score usually runs a bit low
>
> save the new zip in Downloads when done

**10.**
> the top 3 is much better now. one fix on the trust page: it says stuck POs often get released and delivered together, but we tested that and it was not proven. write only what the numbers show. also say the range should hold 8 out of 10 times but it held 3 out of 5
>
> the CEO asks what ONE thing to chase first. above the top 3, show the single job that gains the most units alone
>
> add a month picker for october to january, all saved at startup so it opens fast. for january show what we should start now, like POs to raise or approve, with the last safe date for each. mark it as a draft plan
>
> add a data problems page: each problem, how many rows, an example, and what we did about it
>
> then build the bonus inbox from value_chain_inbox.csv. group by customer, order, product, part. filters for stage, owner, supplier and severity, search, and counts per stage and owner. one view for the CEO and one for a buyer. be careful, value_at_risk is repeated on every part row, so count it once per product. if any inbox row doesn't match our own data, show it

**11.**
> i tested docker on my laptop and it works, same 39.1%. but after the build it took about 9 minutes before the page opened. the readme says 2 minutes
>
> please fix this before adding more months. open the website right away and show a simple "calculating, please wait" page with progress. calculate december first so it can be used quickly, then do the other months in the background
>
> also make the calculation itself much faster, the results must stay the same. check the numbers before and after. then write the real time in the readme

**12.**
> i tested the app in the browser and clicked through it. some fixes
>
> on a normal laptop screen i have to scroll to see what to chase. show the one job to do first right under the main score, before the chart
>
> the day page says "we expect to build 626 of 900 units planned for wed 16 dec". it sounds like they are built on that day. make it clear it means by 31 dec, and also show how many on the day itself
>
> what-if opens on SO-172 and the result is 39% to 39%, so it looks broken. start with an example that really changes the score, and if nothing changes say which other parts are missing
>
> in a small window the boxes on top get cut off, fix that. for january show only the top 5 jobs first and the rest behind a click
>
> give the new zip after this

**13.**
> looks good, i'm happy with the screens. last small fixes, then we freeze the app
>
> month screen says 13.5 crore at risk and inbox says 34.8 crore. write on both screens what each one counts so nobody thinks one is wrong
>
> inbox CEO view title is a question. make it the answer, like which customer has the most value at risk and how much
>
> then write all 4 documents using the submission_template: 01_PARAMETERS, 02_DATA_NOTES, 03_BACKTEST and 04_AI_USAGE. simple english, short, real numbers only. in parameters include the ones we tried and dropped. in backtest show how the score changed from A to F, what each step fixed, and where it is still wrong
>
> for 04_AI_USAGE use only what really happened in this chat, and copy my prompts exactly.
>
> give me the 4 documents and the new zip

**14.**
> i tested the new zip with docker on my laptop. website opened in 14 seconds, december was ready after about 4 minutes and all months after about 6 minutes
>
> december is not really first. the code runs all 4 months at the same time, so october and november finished before december. run december alone first, then the others after it. the results must stay the same
>
> write these real times in the readme, not a guess. and remove lines like "slower than this machine", a judge won't know which machine that is

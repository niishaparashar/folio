import { test, expect } from '@playwright/test'

test.use({ baseURL: 'http://127.0.0.1:5173', viewport: { width: 1280, height: 900 } })

test('register, sign in, recover a saved draft, publish an immutable article, and search', async ({ page }) => {
    test.setTimeout(60_000)
    const suffix = Date.now().toString(36)
    const email = `ui-${suffix}@example.test`
    const password = `Folio-disposable-password-${suffix}`
    const headline = `Browser smoke ${suffix}`
    const paragraph = 'Good engineering requires care and clear thinking. I found that small tests make changes safer. This dispatch records a simple observation about debugging and learning from production incidents.'
    const content = (paragraph + '\n\n').repeat(150).trim()
    expect(content.length).toBeGreaterThan(20_000)

    await page.goto('/register')
    await expect(page.getByLabel('Email')).toBeVisible()
    expect((await page.getByLabel('Email').boundingBox()).height).toBeGreaterThanOrEqual(42)
    await page.getByLabel('Email').fill(email)
    await page.getByLabel('Username').fill(`ui_${suffix}`)
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: /create account/i }).click()
    await expect(page).toHaveURL(/\/login$/)
    await page.getByLabel('Email').fill(email)
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: /sign in/i }).click()
    await expect(page).toHaveURL(/\/posts$/)

    // Posts feed layout: core actions sit under the masthead, controls share a baseline,
    // and the sidebar aligns with the feed instead of floating outside its grid.
    const heroTitle = page.getByRole('heading', { name: 'Ideas worth reading' })
    const startWriting = page.getByRole('link', { name: 'Start writing →', exact: true })
    const myDrafts = page.getByRole('link', { name: 'My drafts', exact: true })
    const search = page.getByLabel('Search posts')
    const tag = page.getByLabel('Tag', { exact: true })
    const searchButton = page.getByRole('button', { name: 'Search', exact: true })
    const clearButton = page.getByRole('button', { name: 'Clear', exact: true })
    await expect(startWriting).toBeVisible()
    await expect(myDrafts).toBeVisible()
    await expect(search).toBeVisible()
    const boxes = await Promise.all([heroTitle, startWriting, myDrafts, search, tag, searchButton, clearButton].map(item => item.boundingBox()))
    const [titleBox, startBox, draftBox, searchBox, tagBox, searchButtonBox, clearButtonBox] = boxes
    expect(Math.abs((startBox.x + draftBox.x + draftBox.width) / 2 - (titleBox.x + titleBox.width / 2))).toBeLessThan(3)
    for (const box of [tagBox, searchButtonBox, clearButtonBox]) {
        expect(Math.abs(box.y - searchBox.y)).toBeLessThan(2)
        expect(Math.abs(box.height - searchBox.height)).toBeLessThan(2)
    }
    const filters = page.locator('.folio-posts-filters')
    const sidebar = page.locator('.folio-posts-sidebar')
    const desktopFilters = await filters.boundingBox()
    const desktopSidebar = await sidebar.boundingBox()
    expect(Math.abs(desktopFilters.y - desktopSidebar.y)).toBeLessThan(2)

    // Narrow view: form inputs span the feed width, controls remain in bounds,
    // and sidebar cards move below the article feed.
    await page.setViewportSize({ width: 390, height: 844 })
    await expect(search).toBeVisible()
    const mobileSearch = await search.boundingBox()
    const mobileTag = await tag.boundingBox()
    expect(mobileTag.y).toBeGreaterThan(mobileSearch.y + mobileSearch.height)
    expect(Math.abs(mobileSearch.width - mobileTag.width)).toBeLessThan(2)
    const mobileSearchButton = await searchButton.boundingBox()
    const mobileClearButton = await clearButton.boundingBox()
    expect(Math.abs(mobileSearchButton.y - mobileClearButton.y)).toBeLessThan(2)
    const mobileFeed = await page.locator('.folio-posts-layout main').boundingBox()
    const mobileSidebar = await sidebar.boundingBox()
    expect(mobileSidebar.y).toBeGreaterThanOrEqual(mobileFeed.y + mobileFeed.height)
    expect(await page.locator('.folio-posts-page').evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBeTruthy()
    await page.setViewportSize({ width: 1280, height: 900 })

    await page.goto('/posts/create')
    await expect(page.locator('.folio-editor-workspace')).toBeVisible()
    expect((await page.locator('.folio-editor-workspace').boundingBox()).width).toBeLessThanOrEqual(1053)
    await page.setViewportSize({ width: 390, height: 844 })
    const panels = page.locator('.folio-editor-workspace .folio-editor-panel')
    const firstPanel = await panels.nth(0).boundingBox()
    const secondPanel = await panels.nth(1).boundingBox()
    expect(secondPanel.y).toBeGreaterThanOrEqual(firstPanel.y + firstPanel.height)
    await page.setViewportSize({ width: 1280, height: 900 })
    await page.getByRole('textbox', { name: 'Research topic' }).fill('Urban trees')
    await expect(page.getByTestId('research-actions').getByRole('button', { name: 'AI Research' })).toBeVisible()
    await expect(page.getByTestId('research-actions').getByRole('button', { name: 'Find Sources' })).toBeVisible()
    await page.getByRole('button', { name: 'AI Research' }).click()
    await expect(page.getByText(/AI research is not configured/)).toBeVisible()
    // The real research surface renders substantive paragraphs with only retrieved source links.
    let researchRequests = 0
    let sourceRequests = 0
    await page.route('**/api/ai/generate-blog/', route => {
        researchRequests++
        return route.fulfill({
            status: 200, contentType: 'application/json',
            body: JSON.stringify({topic: 'Urban trees', content: 'Urban trees provide shade. [1](<https://en.wikipedia.org/?curid=587>)\n\n## Where trees help\n\n- Planting location matters.\n\n[Invented link](https://invented.example)',
                generation: 'model', disclaimer: 'AI synthesis, not a fact-check.',
                sources: [{id: 1, title: 'Urban tree', url: 'https://en.wikipedia.org/?curid=587',
                    provider: 'Wikipedia', kind: 'Encyclopedia introduction', description: 'Background.', evidence_available: true}],
                warnings: []}),
        })
    })
    await page.getByRole('button', { name: 'AI Research' }).click()
    await expect(page.getByText(/RESEARCH BRIEF · URBAN TREES/)).toBeVisible()
    await expect(page.getByTestId('research-brief').getByText(/Urban trees provide shade/)).toBeVisible()
    await expect(page.getByRole('link', { name: 'Source 1: Urban tree' })).toHaveAttribute('href', 'https://en.wikipedia.org/?curid=587')
    await expect(page.getByRole('link', { name: 'Invented link' })).toHaveCount(0)
    await expect(page.getByText('Invented link', { exact: true })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Where trees help' })).toBeVisible()
    await expect(page.getByTestId('research-brief').getByRole('listitem').filter({ hasText: 'Planting location matters.' })).toBeVisible()
    await page.route('**/api/ai/research-sources/', route => {
        sourceRequests++
        return route.fulfill({
            status: 200, contentType: 'application/json',
            body: JSON.stringify({ topic: 'Urban trees', search_query: 'Urban tree shade', disclaimer: 'Source metadata.',
                sources: [{ title: 'Independent urban tree source', url: 'https://en.wikipedia.org/wiki/Urban_tree',
                    provider: 'Wikipedia', kind: 'Background', description: 'Independent result.' }] }),
        })
    })
    const researchHeader = page.getByRole('button', { name: /RESEARCH BRIEF · URBAN TREES/i })
    const sourceHeader = page.getByRole('button', { name: /Source results · Urban trees/i })
    const brief = page.getByTestId('research-brief')
    const independentLink = page.getByRole('link', { name: 'Independent urban tree source' })

    await page.getByRole('button', { name: 'Find Sources' }).click()
    await expect(independentLink).toBeVisible()
    await expect(page.getByText('Search terms: Urban tree shade', { exact: true })).toBeVisible()
    await expect(brief).toBeHidden()
    await expect(researchHeader).toHaveAttribute('aria-expanded', 'false')
    await expect(sourceHeader).toHaveAttribute('aria-expanded', 'true')

    await page.getByRole('button', { name: 'AI Research' }).click()
    await expect(brief).toBeVisible()
    await expect(independentLink).toBeHidden()
    await expect(sourceHeader).toHaveAttribute('aria-expanded', 'false')
    await expect(researchHeader).toHaveAttribute('aria-expanded', 'true')

    await sourceHeader.click()
    await expect(independentLink).toBeVisible()
    await expect(brief).toBeHidden()
    await researchHeader.click()
    await expect(brief).toBeVisible()
    await expect(independentLink).toBeHidden()
    await page.getByRole('button', { name: 'Find Sources' }).click()
    await expect(independentLink).toBeVisible()
    await expect(brief).toBeHidden()
    expect(researchRequests).toBe(1)
    expect(sourceRequests).toBe(1)
    await sourceHeader.click()
    await expect(independentLink).toBeHidden()
    await expect(brief).toBeHidden()
    await page.unroute('**/api/ai/research-sources/')
    await page.unroute('**/api/ai/generate-blog/')

    await page.getByRole('textbox', { name: 'Headline' }).fill(headline)
    await page.getByRole('textbox', { name: 'Article content' }).fill(content)
    await page.getByLabel(/tags \(comma separated\)/i).fill('browser-testing')
    await expect(page.getByText('Draft saved to Folio')).toBeVisible()
    await page.getByRole('button', { name: 'CLOSE' }).click()
    await expect(page).toHaveURL(/\/posts\/drafts$/)
    await expect(page.getByRole('heading', { name: headline })).toBeVisible()
    await page.getByRole('link', { name: /continue writing/i }).click()
    await expect(page.getByRole('textbox', { name: 'Headline' })).toHaveValue(headline)
    await expect(page.getByRole('textbox', { name: 'Article content' })).toHaveValue(content)
    await page.getByRole('button', { name: /publish/i }).click()
    await expect(page.getByRole('heading', { name: headline })).toBeVisible()
    await page.getByRole('button', { name: /analyze writing style/i }).click()
    await expect(page.getByText('Writing style analysis', { exact: true })).toBeVisible()
    await expect(page.getByTestId('human-score')).toBeVisible()
    await expect(page.getByTestId('ai-score')).toBeVisible()
    await expect(page.getByTestId('analysis-criterion')).toHaveCount(6)
    await expect(page.getByTestId('analysis-criterion').first()).toBeHidden()
    await page.getByText('View scoring details and metrics', { exact: true }).click()
    await expect(page.getByTestId('analysis-criterion').first()).toBeVisible()
    await expect(page.getByText('Average sentence length', { exact: true })).toBeVisible()
    await expect(page.getByText(/Estimated words per sentence/)).toHaveCount(0)
    await expect(page.getByText(/Read the passage aloud/)).toHaveCount(0)
    await page.getByText('View scoring details and metrics', { exact: true }).click()
    await expect(page.getByTestId('analysis-criterion').first()).toBeHidden()
    await expect(page.getByText(new RegExp(`^${content.split(/\s+/).length} words ·`))).toBeVisible()
    const back = page.locator('.folio-post-detail-back').getByRole('button', { name: /Back/i })
    await expect(back).toBeInViewport()
    const backPosition = await back.boundingBox()
    expect(backPosition.y).toBeLessThan(120)
    const human = parseInt(await page.getByTestId('human-score').innerText())
    const ai = parseInt(await page.getByTestId('ai-score').innerText())
    expect(human + ai).toBe(100)
    await expect(page.getByText(/not probabilities of authorship/)).toBeVisible()

    await expect(page.getByRole('link', { name: 'Edit', exact: true })).toHaveCount(0)
    const publishedUrl = page.url()
    await page.goto(publishedUrl + '/edit')
    await expect(page).toHaveURL(publishedUrl)
    await expect(page.getByRole('heading', { name: headline })).toBeVisible()
    await expect(page.getByRole('textbox', { name: 'Article content' })).toHaveCount(0)
    await page.goto('/posts')
    await page.getByLabel('Search posts').fill(headline)
    await page.getByRole('button', { name: 'Search', exact: true }).click()
    await expect(page.getByRole('heading', { name: headline })).toBeVisible()
    await page.locator('article').filter({ hasText: headline }).getByRole('link', { name: /read more/i }).click()
    await page.getByRole('button', { name: /analyze writing style/i }).scrollIntoViewIfNeeded()
    await expect(back).toBeInViewport()
    await page.setViewportSize({ width: 390, height: 844 })
    await page.getByRole('button', { name: /analyze writing style/i }).scrollIntoViewIfNeeded()
    await expect(back).toBeInViewport()
    expect((await back.boundingBox()).y).toBeLessThan(150)
    await back.click()
    await expect(page).toHaveURL(/\/posts$/)
    await page.setViewportSize({ width: 1280, height: 900 })
    await page.goto(`/profile/ui_${suffix}`)
    const profile = page.locator('.folio-profile-row')
    await expect(profile.getByRole('button', { name: 'Edit profile' })).toBeVisible()
    await expect(profile.getByRole('link', { name: /write a post|my drafts/i })).toHaveCount(0)
    await expect(page.locator('header').getByRole('link', { name: 'Write', exact: true })).toBeVisible()
    await expect(page.locator('header').getByRole('link', { name: 'Drafts', exact: true })).toBeVisible()
})

test('landing analyzer sample restores the six score breakdown', async ({ page }) => {
    await page.goto('/#analyzer')
    const demo = page.locator('#analyzer')
    await expect(demo.getByLabel('Your writing sample')).toHaveAttribute('maxlength', '100000')
    await demo.getByRole('button', { name: /use sample text/i }).scrollIntoViewIfNeeded()
    await demo.getByRole('button', { name: /use sample text/i }).click()
    await expect(demo.getByTestId('human-score')).toBeVisible()
    await expect(demo.getByTestId('ai-score')).toBeVisible()
    await expect(demo.getByTestId('analysis-criterion')).toHaveCount(6)
    await expect(demo.getByTestId('analysis-criterion').first()).toBeHidden()
    await demo.getByText('View scoring details and metrics', { exact: true }).click()
    await expect(demo.getByTestId('analysis-criterion').first()).toBeVisible()
    const human = parseInt(await demo.getByTestId('human-score').innerText())
    const ai = parseInt(await demo.getByTestId('ai-score').innerText())
    expect(human + ai).toBe(100)
    await page.setViewportSize({ width: 390, height: 844 })
    expect(await page.getByTestId('site-nav').evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBeTruthy()
})


test('research answers a direct question without mandatory headings and labels unsourced knowledge', async ({ page }) => {
    const suffix = Date.now().toString(36)
    const email = `answer-${suffix}@example.test`
    const password = `Folio-disposable-password-${suffix}`
    await page.goto('/register')
    await page.getByLabel('Email').fill(email)
    await page.getByLabel('Username').fill(`answer_${suffix}`)
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: /create account/i }).click()
    await expect(page).toHaveURL(/\/login$/)
    await page.getByLabel('Email').fill(email)
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: /sign in/i }).click()
    await expect(page).toHaveURL(/\/posts$/)

    const question = 'why did companies shifting to post quantum encrption'
    const paragraph = 'Companies are moving to post-quantum cryptography to prepare for future quantum threats.'
    await page.route('**/api/ai/generate-blog/', route => {
        expect(route.request().postDataJSON()).toEqual({ topic: question })
        return route.fulfill({
            status: 200, contentType: 'application/json',
            body: JSON.stringify({
                topic: question, content: paragraph + '\n\n**Harvest now, decrypt later** is another reason to prepare early.\n\n' +
                    '| Category | Representative algorithms | Key idea |\n| --- | --- | --- |\n| Lattice-based | ML-KEM, ML-DSA | Hard lattice problems |', generation: 'model',
                verification: 'unverified_model_knowledge',
                disclaimer: 'AI-generated answer from model knowledge; no retrieved sources cited.',
                sources: [], warnings: [],
            }),
        })
    })
    await page.goto('/posts/create')
    await page.getByRole('textbox', { name: 'Research topic' }).fill(question)
    await page.getByRole('button', { name: 'AI Research' }).click()
    const answer = page.getByTestId('research-brief')
    await expect(answer.getByText(paragraph, { exact: false })).toBeVisible()
    await expect(page.getByText('AI-generated answer from model knowledge; no retrieved sources cited.', { exact: true })).toBeVisible()
    await expect(answer.getByText('Harvest now, decrypt later', { exact: true })).toBeVisible()
    const tableRegion = answer.getByRole('region', { name: 'Research answer table' })
    const table = tableRegion.getByRole('table')
    await expect(table).toBeVisible()
    await expect(table.getByRole('columnheader', { name: 'Representative algorithms' })).toBeVisible()
    await expect(table.getByRole('cell', { name: 'ML-KEM, ML-DSA' })).toBeVisible()
    await expect(tableRegion).toHaveCSS('overflow-x', 'auto')
    await expect(answer.getByText('| Category |', { exact: false })).toHaveCount(0)
    await expect(answer.getByText(/Sources cited in this answer/)).toHaveCount(0)
    await expect(answer.getByRole('heading')).toHaveCount(0)
    await expect(answer.getByRole('link')).toHaveCount(0)
})



test('profile and article images persist, private draft media stays private until publication', async ({ page }) => {
    test.setTimeout(60_000)
    const suffix = Date.now().toString(36)
    const username = `media_${suffix}`
    const email = `media-${suffix}@example.test`
    const password = `Folio-disposable-password-${suffix}`
    const file = {
        name: 'folio-test.png', mimeType: 'image/png',
        buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFElEQVR4nGP0rl3FgA0wYRUdtBIAJOQBgk8ofKkAAAAASUVORK5CYII=', 'base64')
    }

    await page.goto('/register')
    await page.getByLabel('Email').fill(email)
    await page.getByLabel('Username').fill(username)
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: /create account/i }).click()
    await expect(page).toHaveURL(/\/login$/)
    await page.getByLabel('Email').fill(email)
    await page.getByLabel('Password').fill(password)
    await page.getByRole('button', { name: /sign in/i }).click()
    await expect(page).toHaveURL(/\/posts$/)

    await page.goto(`/profile/${username}`)
    await expect(page.getByTestId('navbar-avatar-initial')).toHaveText(username.charAt(0).toUpperCase())
    await page.getByLabel('Upload profile picture').setInputFiles(file)
    const avatar = page.getByRole('img', { name: `Profile picture of @${username}` })
    await expect(avatar).toBeVisible()
    await expect.poll(() => avatar.evaluate(img => img.complete && img.naturalWidth > 0)).toBe(true)
    const navAvatar = page.getByTestId('navbar-avatar-image')
    await expect(navAvatar).toBeVisible()
    await expect(navAvatar).toHaveAttribute('src', await avatar.getAttribute('src'))
    await expect.poll(() => navAvatar.evaluate(img => img.complete && img.naturalWidth > 0)).toBe(true)
    await page.reload()
    await expect(avatar).toBeVisible()
    await expect.poll(() => avatar.evaluate(img => img.complete && img.naturalWidth > 0)).toBe(true)
    await expect(navAvatar).toBeVisible()
    await expect(navAvatar).toHaveAttribute('src', await avatar.getAttribute('src'))
    await page.getByRole('button', { name: 'Remove photo' }).click()
    await expect(navAvatar).toHaveCount(0)
    await expect(page.getByTestId('navbar-avatar-initial')).toHaveText(username.charAt(0).toUpperCase())

    await page.goto('/posts/create')
    await page.getByRole('textbox', { name: 'Headline' }).fill(`Image test ${suffix}`)
    const article = page.getByRole('textbox', { name: 'Article content' })
    await article.fill('# A short article\n\n**containing** a real uploaded image.')
    await page.getByLabel('Upload article image').setInputFiles(file)
    await expect(article).toHaveValue(/!\[Image\]\(\/api\/posts\/images\/[0-9a-f-]+\/\)/i)
    const path = (await article.inputValue()).match(/\/api\/posts\/images\/[0-9a-f-]+\//i)[0]
    const anonymousDraftRead = await page.request.get(path)
    expect(anonymousDraftRead.status()).toBe(404)
    const preview = page.getByRole('img', { name: 'Uploaded article image preview' })
    await expect(preview).toBeVisible()
    await expect.poll(() => preview.evaluate(img => img.complete && img.naturalWidth > 0)).toBe(true)
    await expect(page.getByText('Draft saved to Folio')).toBeVisible()
    await page.getByRole('button', { name: 'CLOSE', exact: true }).click()
    await expect(page).toHaveURL(/\/posts\/drafts$/)
    await page.getByRole('link', { name: /continue writing/i }).click()
    await expect(article).toHaveValue(new RegExp(path.replaceAll('/', '\\/')))
    await expect(preview).toBeVisible()
    await expect.poll(() => preview.evaluate(img => img.complete && img.naturalWidth > 0)).toBe(true)
    await page.getByRole('button', { name: /publish/i }).click()
    await expect(page.getByRole('heading', { name: `Image test ${suffix}` })).toBeVisible()
    const published = page.getByRole('img', { name: 'Image', exact: true })
    await expect(published).toBeVisible()
    await expect.poll(() => published.evaluate(img => img.complete && img.naturalWidth > 0)).toBe(true)
    const anonymousPublishedRead = await page.request.get(path)
    expect(anonymousPublishedRead.status()).toBe(200)
    expect(anonymousPublishedRead.headers()['content-type']).toContain('image/webp')
    await page.goto('/posts')
    const feedCard = page.locator('article').filter({ hasText: `Image test ${suffix}` })
    await expect(feedCard.getByText('A short article containing a real uploaded image.', { exact: true })).toBeVisible()
    const thumb = feedCard.locator('.folio-preview-thumbnail img')
    await expect(thumb).toHaveAttribute('src', path)
    await thumb.scrollIntoViewIfNeeded()
    await expect.poll(() => thumb.evaluate(img => img.complete && img.naturalWidth > 0)).toBe(true)
    expect(await feedCard.innerText()).not.toContain('/api/posts/images/')
    expect(await feedCard.innerText()).not.toContain('**containing**')
    await page.setViewportSize({ width: 390, height: 844 })
    await expect(thumb).toBeVisible()
    expect(await feedCard.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true)
    await page.goto(`/profile/${username}`)
    const profileCard = page.locator('article').filter({ hasText: `Image test ${suffix}` })
    await expect(profileCard.getByText('A short article containing a real uploaded image.', { exact: true })).toBeVisible()
    await expect(profileCard.locator('.folio-preview-thumbnail img')).toHaveAttribute('src', path)
})

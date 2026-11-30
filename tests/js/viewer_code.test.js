// Run by tests/test_viewer_js.py: node tests/js/viewer_code.test.js
const assert = require('node:assert/strict');
const path = require('node:path');
const { MarkdownViewerBase } = require(path.join(__dirname, '..', '..', 'src', 'diary_md', 'viewer', 'md-viewer-common.js'));

const v = new MarkdownViewerBase('unused');
const tests = {
    'a fenced block is shown verbatim, # lines included': () => {
        const html = v.markdownToHtml('Before\n\n```\n# not a heading\n* not a list\n**not bold** [x](https://example.com)\n\n  indented\n```\n\nAfter');
        assert.equal(
            html,
            '<p>Before</p>\n'
            + '<pre><code># not a heading\n* not a list\n**not bold** [x](https://example.com)\n\n  indented</code></pre>\n'
            + '<p>After</p>\n'
        );
    },
    'tilde fences and info strings work too': () => {
        const html = v.markdownToHtml('~~~ sh\n## x\n~~~');
        assert.equal(html, '<pre><code>## x</code></pre>\n');
    },
    'HTML in a code block stays text': () => {
        assert.equal(v.markdownToHtml('```\n<b>x</b>\n```'), '<pre><code>&lt;b&gt;x&lt;/b&gt;</code></pre>\n');
    },
    'a fence closes an open list and paragraph': () => {
        assert.equal(v.markdownToHtml('* a\n```\nb\n```'), '<ul>\n<li>a</li>\n</ul>\n<pre><code>b</code></pre>\n');
        assert.equal(v.markdownToHtml('a\n```\nb\n```'), '<p>a</p>\n<pre><code>b</code></pre>\n');
    },
    'an unclosed fence runs to the end': () => {
        assert.equal(v.markdownToHtml('```\n# x'), '<pre><code># x</code></pre>\n');
    },
    'a shorter or different fence does not close it': () => {
        assert.equal(v.markdownToHtml('````\n```\n~~~\n````'), '<pre><code>```\n~~~</code></pre>\n');
    },
    'a control character cannot smuggle a code block into a link': () => {
        const html = v.markdownToHtml('[x](\u00010\u0001)\n\n```\njavascript:alert(1)\n```');
        assert.ok(!html.includes('href="javascript:'), html);
    },
    'a backtick in a backtick fence\'s info string makes it inline code': () => {
        assert.equal(v.markdownToHtml('```foo``` bar\n# h'), '<p>```foo``` bar</p>\n<h1>h</h1>\n');
        assert.equal(v.markdownToHtml('~~~ a`b\nx\n~~~'), '<pre><code>x</code></pre>\n');
    },
};

let failed = 0;
for (const [name, fn] of Object.entries(tests)) {
    try { fn(); } catch (e) { failed++; console.log(`FAIL ${name}: ${e.message}`); }
}
if (failed) process.exit(1);
console.log(`${Object.keys(tests).length} passed`);

const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
for (const en of [true,false]) {
const blog = fs.readFileSync(__dirname+'/../docs/'+(en?'index.html':'zh.html'),'utf8')
assert(blog.includes(en?'<html lang="en">':'<html lang="zh-CN">'))
assert.deepEqual([...blog.matchAll(/ href="([^"]+)"/g)].map(x=>x[1]),[en?'zh.html':'index.html'])
assert(blog.includes(en?'>中文</a>':'>English</a>'))
if(en) assert(!/[\u4e00-\u9fff]/.test(blog.replace('中文','')))
const svg = en?'img/method-en.svg':'img/method.svg'
const example = en?'One episode, step by step':'一轮任务怎么执行'
const improvements = en?'Five changes to the control loop':'逐项改进'
const label = en?'Table':'表'
const elements = {time:{value:30}}
vm.runInNewContext(blog.match(/<script id="clock-script">([\s\S]+?)<\/script>/)[1],{document:{getElementById:id=>elements[id]??={style:{}},querySelectorAll:()=>[]}})
for (const [t,b,n] of [[30,29,49],[60,77,71],[180,83,76]]) {
  elements.time.value=t
  elements.time.oninput()
  assert.equal(elements.bn.textContent,b+' / 90')
  assert.equal(elements.nn.textContent,n+' / 90')
}
console.log('All 3 deadline comparisons passed')

const anchors = [...blog.matchAll(/<h2 id="([^"]+)"/g)].map(match=>match[1])
assert.deepEqual(anchors, ['intro','method','setup','results'])
const method = blog.split('<h2 id="method"')[1].split('<h2 id="setup"')[0]
assert(method.indexOf(svg) >= 0)
assert(method.indexOf(svg) < method.indexOf(example))
assert(method.indexOf(example) < method.indexOf(improvements))
assert.equal((method.match(/<h4>/g)||[]).length, 5)
for (const n of [0,16,40,101,165]) {
  const file = 'img/butter/'+String(n).padStart(4,'0')+'.jpg'
  assert(method.includes('id="step-'+n+'"'))
  assert(method.includes('for="step-'+n+'"'))
  assert(method.includes('id="frame-'+n+'"'))
  assert(method.includes('src="'+file+'"'))
  assert(blog.includes('#step-'+n+':checked~.record #frame-'+n+'{display:block}'))
  assert(fs.existsSync(__dirname+'/../docs/'+file))
}
console.log('Method diagram, flow, five improvements and matching views passed')

assert(!/<iframe\b|window\.open|location\./i.test(blog))
assert.equal((blog.match(/<video /g)||[]).length,5)
assert.equal((blog.match(/<table\b/g)||[]).length,9)

const main = blog.split('aria-label="'+label+' 2">')[1].split('</table>')[0]
for(const val of ['83 / 90','76 / 90','31.5%','20.24%','−688.01','−7.64']) assert(main.includes(val))
assert(!blog.split('aria-label="'+label+' 3">')[1].split('</table>')[0].includes('180 '))
const sections = [...blog.matchAll(/<h3>4\.\d\s+([^<]+)<\/h3>/g)].map(m => m[1])
assert.deepEqual(sections,en?['Main comparison','Deadlines and task completion','Ablations','Instruction groups and mid-task changes','Why are the gains smaller than in computer use?','Trajectory replays and trial records']:['主实验','时间预算与任务完成率','消融实验','分组结果与改令响应',
  '为什么 RUA 的加速没有 CUA 那么明显','轨迹回放与逐局结果'])
assert.equal((blog.match(/class="segline"/g)||[]).length,12)
for(const m of blog.matchAll(/(?:src|poster)="([^"]+)"/g)) assert(fs.existsSync(__dirname+'/../docs/'+m[1]))
const clips=Array.from({length:5},()=>({querySelector(){return {pause(){}}}}))
const clipKeys=clips.map(()=>({setAttribute(k,v){this[k]=v}}))
const logs=[...blog.matchAll(/<tr data-env="(.*?)" data-arm="(.*?)" data-result="(.*?)">(.*?)<\/tr>/g)]
    .map(m=>({dataset:{env:m[1],arm:m[2],result:m[3]},textContent:m[4]}))
assert.equal(logs.length,90)
const widgets={cases:{children:logs,parentElement:{parentElement:{}}},zview:{classList:{toggle:()=>true}}}
vm.runInNewContext(blog.match(/<script id="page-script">([\s\S]+?)<\/script>/)[1],{
  document:{getElementById:id=>widgets[id]??={value:'',setAttribute(){}},
            querySelectorAll:sel=>sel==='.clip'?clips:clipKeys}
})
assert.equal(clips.filter(f=>!f.hidden).length,1)
clipKeys[4].onclick()
assert(clips[0].hidden && !clips[4].hidden)
assert.equal(clipKeys[4]['aria-pressed'],'true')
assert(widgets.counts.textContent.includes(en?'90 pairs':'90 对'))

assert(logs.every(r=>r.dataset.env==='LIBERO'))
widgets.arm.value='AB';widgets.arm.oninput()
assert.equal(logs.filter(r=>!r.hidden).length,60)
widgets.reset.onclick()
widgets.result.value='lost';widgets.result.oninput()
assert.equal(logs.filter(r=>!r.hidden).length,9)
widgets.reset.onclick()
widgets.query.value='libero_object_t6@10-O';widgets.query.oninput()
assert.equal(logs.filter(r=>!r.hidden).length,1)
widgets.reset.onclick()
assert.equal(logs.filter(r=>!r.hidden).length,90)
console.log('90 paired rows, five videos, media paths, time chart and filters passed')

}

async function checkCitations() {
  const bib = fs.readFileSync(__dirname+'/../docs/skyruar.bib','utf8').trim()
  assert(bib.includes('author = {{Codex} and Zheng, Guangting}'))
  const cff=fs.readFileSync(__dirname+'/../CITATION.cff','utf8')
  assert(cff.includes('authors:\n  - name: "Codex"\n  - family-names: "Zheng"\n    given-names: "Guangting"'))
  for (const locale of ['index','zh']) {
    const text=fs.readFileSync(__dirname+'/../docs/'+locale+'.html','utf8')
    const en = locale==='index'
    const author=en?'Guangting Zheng':'郑光庭'
    const expected=['Codex',author]
    assert.deepStrictEqual([...text.matchAll(/class="who">([^<]+)</g)].map(m=>m[1]),expected)
    for (const field of ['author','citation_author']) {
      const tags=new RegExp('<meta name="'+field+'" content="([^"]+)">','g')
      assert.deepStrictEqual([...text.matchAll(tags)].map(m=>m[1]),expected)
    }
    for (const file of ['README','docs/blog']) {
      const md=fs.readFileSync(__dirname+'/../'+file+(en?'':'.zh-CN')+'.md','utf8')
      assert(md.includes('**Codex** · **'+author+'**'))
      assert(md.includes(bib))
    }
    assert(text.includes(en?'University of Science and Technology of China':'中国科学技术大学'))
    assert(text.indexOf('class="byline"') < text.indexOf('id="intro"'))
    assert.equal(text.split('<code id="bibtex">')[1].split('</code>')[0],bib)
    let click, copied, selected
    const field={textContent:bib}, status={}
    const button={addEventListener:(event, callback)=>{assert.equal(event,'click');click=callback}}
    const nodes={bibtex:field,'copy-bib':button,'copy-status':status}
    const document={getElementById:k=>nodes[k],createRange:()=>({selectNodeContents:v=>{selected=v}})}
    const navigator={clipboard:{writeText:async content=>{copied=content}}}
    const window={getSelection:()=>({removeAllRanges(){},addRange(){}})}
    vm.runInNewContext(text.match(/<script id="copy-citation">([\s\S]+?)<\/script>/)[1],{document,navigator,window})
    await click()
    assert.equal(copied,bib)
    assert(status.textContent)
    navigator.clipboard=null
    await click()
    assert.equal(selected,field)
  }
}
checkCitations().then(()=>console.log('Both bylines and BibTeX copy and selection paths passed')).catch(e=>{console.error(e);process.exitCode=1})

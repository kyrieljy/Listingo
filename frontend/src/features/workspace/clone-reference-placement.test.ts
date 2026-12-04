import { describe, expect, it } from 'vitest'
import { cloneReferencePlacement } from './clone-reference-placement'

const rect=(left:number,top:number,width:number,height:number)=>({left,top,width,height,right:left+width,bottom:top+height})
describe('nearest reference preview placement',()=>{
  it('uses the nearby right side for a bottom-row button instead of jumping above the image',()=>{
    const image=rect(742,660,556,540),trigger=rect(1120,1240,28,28)
    const popup=cloneReferencePlacement(trigger,image,{width:2550,height:1350})!
    expect(popup.left).toBe(1306)
    expect(popup.top+popup.height).toBeLessThanOrEqual(1350)
    expect(popup.top).toBeGreaterThan(1000)
    expect(popup.height).toBe(244)
  })
  it('uses the nearby bottom when there is enough room',()=>{
    const popup=cloneReferencePlacement(rect(1120,600,28,28),rect(742,20,556,550),{width:2550,height:1350})!
    expect(popup.top).toBe(636)
    expect(popup.left).toBe(1012)
  })
  it.each([
    [rect(1500,700,28,28),rect(1300,200,350,480),{width:1720,height:768}],
    [rect(300,700,28,28),rect(16,150,350,510),{width:390,height:844}],
  ])('keeps the popup in the viewport and off the current image', (trigger,image,viewport)=>{
    const popup=cloneReferencePlacement(trigger,image,viewport)!
    expect(popup).not.toBeNull()
    expect(popup.left).toBeGreaterThanOrEqual(8)
    expect(popup.top).toBeGreaterThanOrEqual(8)
    expect(popup.left+popup.width).toBeLessThanOrEqual(viewport.width-8)
    expect(popup.top+popup.height).toBeLessThanOrEqual(viewport.height-8)
    expect(popup.left>=image.right||popup.left+popup.width<=image.left||popup.top>=image.bottom||popup.top+popup.height<=image.top).toBe(true)
  })
})

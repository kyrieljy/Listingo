<script setup lang="ts">
import speaker from '../../assets/clone-showcase/speaker-source-360.webp'
import headphonesOne from '../../assets/clone-showcase/headphones-1-360.webp'
import headphonesDetail from '../../assets/clone-showcase/headphones-detail-360.webp'
import headphonesLifestyle from '../../assets/clone-showcase/headphones-lifestyle-360.webp'
import speakerScene from '../../assets/clone-showcase/speaker-scene-480.webp'
import speakerControls from '../../assets/clone-showcase/speaker-controls-360.webp'
import speakerTexture from '../../assets/clone-showcase/speaker-texture-360.webp'
import speakerInterior from '../../assets/clone-showcase/speaker-interior-360.webp'
import speakerSceneLarge from '../../assets/clone-showcase/speaker-scene-960.webp'
const referencePhotos = [{src:headphonesDetail,alt:'米色耳机耳罩与连接件细节特写'},{src:headphonesOne,alt:'米色耳机石台完整商品图'},{src:headphonesLifestyle,alt:'米色耳机木桌使用场景'}]
</script>

<template>
  <section class="clone-showcase" aria-label="爆款复刻演示">
    <div class="showcase-layout">
      <header>
        <span>LISTINGO CLONE</span>
        <h1>爆款复刻</h1>
      </header>
      <div class="equation">
        <div class="inputs">
          <figure class="source">
            <h2><span>01</span>输入</h2>
            <img class="original" :src="speaker" alt="黑金音箱商品原图" />
            <figcaption>原图商品</figcaption>
          </figure>
          <figure class="reference">
            <h2><span>02</span>场景参考</h2>
            <div class="strip references">
              <img v-for="photo in referencePhotos" :key="photo.src" :src="photo.src" :alt="photo.alt" />
            </div>
            <figcaption>链接参考图</figcaption>
          </figure>
        </div>

        <div class="fusion" aria-hidden="true">
          <span class="spark">✦</span>
          <span class="fusion-label">A.I. FUSION →</span>
        </div>

        <figure class="result">
          <img class="hero" :src="speakerScene" :srcset="`${speakerScene} 480w, ${speakerSceneLarge} 960w`" sizes="(max-width: 600px) 90vw, 35vw" alt="黑金音箱石台场景" />
          <div class="strip details">
            <img :src="speakerControls" alt="金色旋钮特写" />
            <img :src="speakerTexture" alt="音箱材质特写" />
            <img :src="speakerInterior" alt="室内音箱场景" />
          </div>
          <figcaption>复刻生成</figcaption>
        </figure>
      </div>
    </div>
  </section>
</template>

<style scoped>
.clone-showcase {
  min-height: 100%;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  padding: clamp(24px, 4cqw, 48px) 0;
  color: #171a20;
  background-color: var(--canvas, #f2f3f5);
  background-image: radial-gradient(circle, #59627824 .7px, transparent 1px);
  background-size: 13px 13px;
  overflow: hidden;
}
.showcase-layout {
  width: min(70.2%, 850px);
  flex: none;
  margin: auto;
  container-type: inline-size;
}
header { position: relative; z-index: 1; margin-bottom: 9.2cqw; }
header > span { color: #595861; font-size: 11px; letter-spacing: .28em; }
h1 { margin: 4px 0 8px; color: #101318; font-size: clamp(32px, 6.2cqw, 52px); font-weight: 850; line-height: 1.07; letter-spacing: -.045em; }
.equation {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 34.6fr) max-content minmax(0, 56.4fr);
  column-gap: clamp(5px, 1cqw, 9px);
  isolation: isolate;
}
figure { margin: 0; min-width: 0; }
.inputs, .result {
  border: 1px solid #ffffffe8;
  border-radius: clamp(10px, 1.6cqw, 15px);
  box-shadow: 0 12px 24px #2834412b, inset 0 0 0 1px #ffffff68;
}
.inputs {
  z-index: 1;
  display: grid;
  grid-template-rows: 1fr auto;
  overflow: hidden;
  background: linear-gradient(155deg, #f3f6f9, #e8edf4);
  color: #37404a;
}
.inputs h2 {
  display: flex;
  align-items: center;
  gap: 5px;
  margin: 0;
  padding: 1.55cqw 1.5cqw;
  font-size: clamp(10px, 1.5cqw, 13px);
  font-weight: 600;
}
.inputs h2 span {
  display: grid;
  place-items: center;
  min-width: 19px;
  height: 19px;
  border-radius: 50%;
  background: #dfe4ea;
  color: #28323e;
}
img { display: block; width: 100%; object-fit: cover; }
.source { display: grid; grid-template-rows: auto 1fr auto; }
.original { width: 80%; height: 18cqw; object-fit: cover; margin: auto; }
figcaption { font-size: clamp(10px, 1.55cqw, 13px); font-weight: 600; text-align: center; }
.source figcaption { display: flex; align-items: center; gap: 8px; padding: 0 11px; }
.source figcaption::before, .source figcaption::after {
  content: "";
  flex: 1;
  border-top: 1px dashed #d1d8e0;
}
.reference figcaption { padding: 1.15cqw 0 1.8cqw; }
.strip { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 2px; }
.references img { aspect-ratio: 3 / 4; }
.fusion { display: grid; justify-items: center; align-self: center; gap: 4px; z-index: 2; transform: translateY(-24%); min-width: 0; }
.spark {
  color: #fff;
  font-size: clamp(14px, 2.4cqw, 20px);
  text-shadow: 0 0 6px #6c42fb, 0 0 14px #935dff;
  animation: clone-spark 3.6s ease-in-out infinite alternate;
}
@keyframes clone-spark {
  from { opacity: .75; }
  to { opacity: 1; text-shadow: 0 0 7px #6c42fb, 0 0 19px #935dff; }
}
.fusion-label {
  white-space: nowrap;
  border: 1px solid #fff9;
  border-radius: 99px;
  background: #f6f7fbcf;
  font-size: clamp(8px, 1.1cqw, 10px);
  line-height: 1.25;
  padding: 5px 7px;
  box-shadow: 0 4px 10px #34286225;
}
.result {
  position: relative;
  display: grid;
  align-content: start;
  padding: clamp(4px, 1cqw, 8px);
  background: linear-gradient(155deg, #f8f6ff, #e4e8fc 80%);
}
.result::before {
  content: "";
  position: absolute;
  z-index: -1;
  pointer-events: none;
  inset: -42%;
  background:
    radial-gradient(ellipse 38% 22% at 50% 23%, #847eff91 8%, #918cff60 40%, #a6aeff29 72%, transparent),
    radial-gradient(ellipse 21% 37% at 77% 51%, #699af58c 8%, #7da8f75c 41%, #a2c1fa26 72%, transparent),
    radial-gradient(ellipse 38% 22% at 50% 77%, #7185e89e 8%, #819cf66b 43%, #a6c0fa2b 73%, transparent),
    radial-gradient(ellipse 21% 36% at 23% 49%, #a08af177 8%, #a590ef4f 42%, #bfb5f322 72%, transparent);
}
.hero { border-radius: 8px 8px 1px 1px; aspect-ratio: 1.59; object-position: center 65%; }
.details { margin-top: 3px; }
.details img { aspect-ratio: 1.53; }
.result figcaption { position: relative; display: grid; place-items: center; min-height: 4.05cqw; color: #2d3648; }
@container clone-canvas (max-width: 860px) {
  .showcase-layout { width: 84%; }
}
@container clone-canvas (max-width: 500px) {
  .clone-showcase { padding: 56px 20px 36px; }
  .showcase-layout { width: min(100%, 360px); margin-block: 0; }
  header { margin-bottom: 24px; }
  .equation { grid-template-columns: minmax(0, 1fr); gap: 12px; }
  .inputs { width: 74%; justify-self: center; }
  .original { height: 33cqw; }
  .fusion { transform: none; }
  .result figcaption { min-height: 30px; }
}
@media (prefers-reduced-motion: reduce) { .spark { animation: none; } }
</style>

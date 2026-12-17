<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { apiClient, imageUrl } from '../api/client'
import ImageLightbox from '../components/ImageLightbox.vue'
import PriceTag from '../components/PriceTag.vue'
import { useCartStore } from '../stores/cart'
import { useOrderDraftStore } from '../stores/orderDraft'
import { useToastStore } from '../stores/toast'
import type { ProductDetail } from '../types'

const route = useRoute()
const router = useRouter()
const orderDraft = useOrderDraftStore()
const cart = useCartStore()
const toast = useToastStore()
const product = ref<ProductDetail | null>(null)
const error = ref<string | null>(null)
const addedFlash = ref(false)
const quantity = ref(1)

const lightboxVisible = ref(false)
const lightboxIndex = ref(0)

const mainImage = computed(
  () => product.value?.images.find((img) => img.is_primary) ?? product.value?.images[0] ?? null,
)
const otherImages = computed(
  () => product.value?.images.filter((img) => img.id !== mainImage.value?.id) ?? [],
)
const galleryImages = computed(() =>
  mainImage.value ? [mainImage.value, ...otherImages.value] : [],
)

const lightboxSrc = computed(() => {
  const image = galleryImages.value[lightboxIndex.value]
  return image ? imageUrl(image.storage_key) : ''
})
const lightboxAlt = computed(() => product.value?.name ?? '')
const hasPrevImage = computed(() => lightboxIndex.value > 0)
const hasNextImage = computed(() => lightboxIndex.value < galleryImages.value.length - 1)

const priceRange = computed(() => {
  if (!product.value?.has_variants || product.value.variants.length === 0) return null
  const prices = product.value.variants.map((v) => v.price)
  const min = Math.min(...prices)
  const max = Math.max(...prices)
  return min === max ? null : { min, max }
})

function openLightbox(storageKey: string) {
  const index = galleryImages.value.findIndex((img) => img.storage_key === storageKey)
  lightboxIndex.value = index >= 0 ? index : 0
  lightboxVisible.value = true
}

function prevImage() {
  if (hasPrevImage.value) lightboxIndex.value -= 1
}

function nextImage() {
  if (hasNextImage.value) lightboxIndex.value += 1
}

function addToOrderDraft() {
  if (!product.value) return
  orderDraft.addItem(product.value.id, 1)
  addedFlash.value = true
  setTimeout(() => {
    addedFlash.value = false
  }, 1200)
  toast.show('已加入訂購清單 ✓', { label: '前往結帳', to: '/order' })
}

const stockLeft = computed(() => product.value?.stock_quantity ?? 0)
const soldOut = computed(() => stockLeft.value <= 0)

function addToCart() {
  if (!product.value || soldOut.value) return
  const qty = Math.min(Math.max(Math.floor(Number(quantity.value)) || 1, 1), stockLeft.value)
  cart.addItem(product.value.id, qty)
  quantity.value = 1
  addedFlash.value = true
  setTimeout(() => {
    addedFlash.value = false
  }, 1200)
  toast.show('已加入購物車 ✓', { label: '前往結帳', to: '/order' })
}

onMounted(async () => {
  try {
    const { data } = await apiClient.get<ProductDetail>(
      `/api/v1/storefront/products/${route.params.slug}`,
    )
    product.value = data
  } catch {
    error.value = '找不到這個商品。'
  }
})
</script>

<template>
  <main class="mx-auto max-w-4xl px-4 py-10">
    <button
      type="button"
      class="mb-6 inline-flex items-center gap-1 text-sm text-taupe hover:text-terracotta"
      @click="router.back()"
    >
      ← 返回商品列表
    </button>

    <p v-if="error" class="text-red-600">{{ error }}</p>
    <div v-else-if="product">
      <div class="grid gap-8 sm:grid-cols-2">
      <div class="aspect-square overflow-hidden rounded-2xl bg-cream-dark shadow-[0_2px_10px_rgba(180,140,110,0.12)]">
        <img
          v-if="mainImage"
          :src="imageUrl(mainImage.storage_key)"
          :alt="product.name"
          class="h-full w-full cursor-zoom-in object-cover"
          @click="openLightbox(mainImage.storage_key)"
        />
        <div v-else class="flex h-full items-center justify-center text-taupe">無圖片</div>
      </div>
      <div>
        <span
          class="inline-block rounded-full px-2 py-0.5 text-xs font-medium"
          :class="product.track_stock ? 'bg-sage/15 text-sage-dark' : 'bg-terracotta-light text-terracotta-dark'"
        >
          {{
            product.track_stock
              ? '現貨'
              : product.requires_material === false
                ? '加購商品'
                : '訂製商品・需選布料'
          }}
        </span>
        <h1 class="mt-2 text-2xl font-bold text-brown">{{ product.name }}</h1>
        <p class="mt-2">
          <PriceTag
            :base-price="product.base_price"
            :effective-price="product.effective_price"
            :is-on-sale="product.is_on_sale"
            :price-range="priceRange"
            size="lg"
          />
        </p>
        <p class="mt-4 whitespace-pre-line text-brown/80">{{ product.description }}</p>

        <div v-if="product.has_variants" class="mt-4 rounded-xl border border-beige bg-cream/40 p-3">
          <p class="text-sm font-medium text-brown">規格選項</p>
          <ul class="mt-1 space-y-1 text-sm text-brown/80">
            <li v-for="variant in product.variants" :key="variant.id" class="flex justify-between">
              <span>{{ variant.name }}</span>
              <span>NT$ {{ variant.price }}</span>
            </li>
          </ul>
          <p class="mt-1 text-xs text-taupe">實際規格選擇請於前往訂購頁時進行。</p>
        </div>

        <div v-if="product.track_stock" class="mt-6">
          <p v-if="soldOut" class="text-sm font-medium text-red-500">已售完</p>
          <p v-else class="text-sm text-taupe">剩 {{ stockLeft }} 件</p>
          <div class="mt-2 flex items-center gap-3">
            <input
              v-model.number="quantity"
              type="number"
              min="1"
              :max="stockLeft"
              :disabled="soldOut"
              aria-label="數量"
              class="w-20 rounded-lg border border-beige px-2 py-2 text-sm focus:border-terracotta focus:outline-none focus:ring-1 focus:ring-terracotta disabled:bg-beige/40"
            />
            <button
              type="button"
              :disabled="soldOut"
              class="rounded-full bg-terracotta px-6 py-2 font-medium text-white transition hover:bg-terracotta-dark disabled:cursor-not-allowed disabled:bg-taupe/40 disabled:hover:bg-taupe/40"
              @click="addToCart"
            >
              {{ soldOut ? '已售完' : addedFlash ? '已加入!' : '加入購物車' }}
            </button>
          </div>
          <p class="mt-2 text-xs text-taupe">此商品為現貨,不需選布料,加入購物車後即可直接下單。</p>
        </div>

        <button
          v-if="!product.track_stock"
          type="button"
          class="mt-6 rounded-full bg-terracotta px-6 py-2 font-medium text-white transition hover:bg-terracotta-dark"
          @click="addToOrderDraft"
        >
          {{ addedFlash ? '已加入!' : '加入訂購清單' }}
        </button>
        <p v-if="!product.track_stock" class="mt-2 text-xs text-taupe">
          {{
            product.requires_material === false
              ? '此商品為加購商品,加入訂購清單後可繼續選購,最後一起前往訂購頁下單,不需選布料。'
              : '此商品為訂製款,加入訂購清單後可繼續選購,最後一起前往訂購頁選布料下單。'
          }}
        </p>
        <p v-if="!product.track_stock" class="mt-1 text-xs text-taupe">
          🧵 訂製品製作期約需 3 週,請預留足夠時間;若能提早完成會另行通知。
        </p>

        <dl
          v-if="Object.keys(product.custom_attributes).length"
          class="mt-6 divide-y divide-beige border-t border-beige text-sm"
        >
          <div
            v-for="(value, key) in product.custom_attributes"
            :key="key"
            class="flex justify-between py-2"
          >
            <dt class="text-taupe">{{ key }}</dt>
            <dd class="text-brown">{{ value }}</dd>
          </div>
        </dl>
      </div>
      </div>

      <div v-if="otherImages.length" class="mt-12">
        <h2 class="mb-4 flex items-center gap-2 text-lg font-bold text-brown">
          <span aria-hidden="true">🎨</span>其他花色參考
        </h2>
        <div class="grid grid-cols-2 gap-6 sm:grid-cols-3 md:grid-cols-4">
          <div
            v-for="image in otherImages"
            :key="image.id"
            class="overflow-hidden rounded-3xl border border-beige bg-white shadow-[0_4px_14px_rgba(180,140,110,0.14)] transition duration-300 hover:-translate-y-1 hover:rotate-1 hover:shadow-[0_10px_24px_rgba(180,140,110,0.24)]"
          >
            <div class="aspect-square bg-cream-dark">
              <img
                :src="imageUrl(image.thumbnail_key ?? image.storage_key)"
                :alt="product.name"
                loading="lazy"
                class="h-full w-full cursor-zoom-in object-cover"
                @click="openLightbox(image.storage_key)"
              />
            </div>
          </div>
        </div>
      </div>
    </div>

    <ImageLightbox
      v-model="lightboxVisible"
      :src="lightboxSrc"
      :alt="lightboxAlt"
      :has-prev="hasPrevImage"
      :has-next="hasNextImage"
      @prev="prevImage"
      @next="nextImage"
    />
  </main>
</template>

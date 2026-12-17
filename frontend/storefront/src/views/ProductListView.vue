<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { apiClient, imageUrl } from '../api/client'
import PriceTag from '../components/PriceTag.vue'
import { useCategoryNav } from '../composables/useCategoryNav'
import { useOrderDraftStore } from '../stores/orderDraft'
import { useToastStore } from '../stores/toast'
import type { Category, ProductListItem } from '../types'

defineOptions({ name: 'ProductListView' })

const products = ref<ProductListItem[]>([])
const categories = ref<Category[]>([])
const loading = ref(true)
const error = ref<string | null>(null)

const orderDraft = useOrderDraftStore()
const toast = useToastStore()
const addedFlash = reactive<Record<number, boolean>>({})

function addToOrderDraft(product: ProductListItem) {
  orderDraft.addItem(product.id, 1)
  addedFlash[product.id] = true
  setTimeout(() => {
    addedFlash[product.id] = false
  }, 1200)
  toast.show('已加入訂購清單 ✓', { label: '前往結帳', to: '/order' })
}

const nav = useCategoryNav(categories)

const inStockProducts = ref<ProductListItem[]>([])
// Optional hero photo: drop a file at public/hero.jpg to use it; otherwise a collage of featured products shows.
const heroSrc = '/hero.jpg'
const heroMissing = ref(false)
const isTopLevel = computed(() => !nav.selectedTop.value && !nav.showingAll.value)
const featuredProducts = computed(() =>
  [...products.value, ...inStockProducts.value].filter((p) => p.is_featured).slice(0, 4),
)
const heroCollage = computed(() =>
  featuredProducts.value.filter((p) => p.primary_thumbnail || p.primary_image).slice(0, 3),
)

onMounted(async () => {
  apiClient
    .get<ProductListItem[]>('/api/v1/storefront/products', { params: { track_stock: true } })
    .then((res) => {
      inStockProducts.value = res.data
    })
    .catch(() => {})
  try {
    const [productsRes, categoriesRes] = await Promise.all([
      apiClient.get<ProductListItem[]>('/api/v1/storefront/products'),
      apiClient.get<Category[]>('/api/v1/storefront/categories'),
    ])
    products.value = productsRes.data
    categories.value = categoriesRes.data
  } catch {
    error.value = '商品暫時載入不出來，請稍後再試，或直接用 LINE 詢問小幫手。'
  } finally {
    loading.value = false
  }
})

const uncategorized = computed(() => products.value.filter((p) => p.category_id === null))

const visibleTopCategories = computed(() => nav.topCategories.value)

const visibleChildCategories = computed(() =>
  nav.childCategories.value.filter((c) => products.value.some((p) => p.category_id === c.id)),
)

const visibleProducts = computed(() => {
  const scope = nav.categoryIdsInScope.value
  if (scope === null) return nav.showingAll.value ? products.value : []
  return products.value.filter((p) => p.category_id !== null && scope.includes(p.category_id))
})

function categoryThumbnail(categoryId: number): string | null {
  const scope = [categoryId, ...categories.value.filter((c) => c.parent_id === categoryId).map((c) => c.id)]
  const match = products.value.find(
    (p) => p.category_id !== null && scope.includes(p.category_id) && (p.primary_thumbnail || p.primary_image),
  )
  return match ? (match.primary_thumbnail ?? match.primary_image) : null
}

function priceRange(product: ProductListItem): { min: number; max: number } | null {
  if (!product.has_variants || product.variants.length === 0) return null
  const prices = product.variants.map((v) => v.price)
  const min = Math.min(...prices)
  const max = Math.max(...prices)
  return min === max ? null : { min, max }
}
</script>

<template>
  <div>
  <section v-if="isTopLevel && !error && (loading || products.length > 0)" class="border-b border-beige bg-terracotta-light/60">
    <div class="mx-auto grid max-w-6xl items-center gap-8 px-4 py-10 md:grid-cols-2 md:py-14">
      <div>
        <h1 class="text-4xl font-bold leading-tight text-brown md:text-5xl">
          想給孩子<br />最好的
        </h1>
        <p class="mt-4 text-sm leading-relaxed text-brown/80 md:text-base">
          Wan's Design 丸藝手作坊。手作圍兜、帽子、包包，<br class="hidden md:inline" />自選布料花色，一針一線為孩子縫製。
        </p>
        <a
          href="#categories"
          class="mt-6 inline-block rounded-full bg-terracotta px-6 py-2.5 text-sm font-medium tracking-wide text-white transition hover:bg-terracotta-dark"
        >
          選購商品
        </a>
      </div>
      <div v-if="!heroMissing || heroCollage.length" class="overflow-hidden rounded-3xl border border-beige bg-cream-dark shadow-[0_4px_14px_rgba(180,140,110,0.14)]">
        <img
          v-if="!heroMissing"
          :src="heroSrc"
          alt=""
          class="aspect-[4/3] w-full object-cover"
          @error="heroMissing = true"
        />
        <div v-else class="grid aspect-[4/3] grid-cols-3 gap-1 bg-white">
          <img
            v-for="p in heroCollage"
            :key="p.id"
            :src="imageUrl(p.primary_thumbnail ?? p.primary_image!)"
            :alt="p.name"
            class="h-full w-full object-cover"
          />
        </div>
      </div>
    </div>
  </section>

  <main class="mx-auto max-w-6xl px-4 py-10">
    <h1 v-if="!isTopLevel" class="mb-2 flex items-center gap-2 text-2xl font-bold text-brown">
      <span aria-hidden="true">🌿</span>商品列表
    </h1>

    <nav v-if="!isTopLevel" class="mb-6 flex items-center gap-1 text-sm text-taupe">
      <button type="button" class="hover:text-terracotta" :class="{ 'font-medium text-terracotta': !nav.selectedTop.value && !nav.showingAll.value }" @click="nav.reset()">
        商品列表
      </button>
      <template v-if="nav.selectedTop.value">
        <span>›</span>
        <button
          type="button"
          class="hover:text-terracotta"
          :class="{ 'font-medium text-terracotta': !nav.selectedSub.value }"
          @click="nav.selectTop(nav.selectedTop.value.slug)"
        >
          {{ nav.selectedTop.value.name }}
        </button>
      </template>
      <template v-if="nav.selectedSub.value">
        <span>›</span>
        <span class="font-medium text-terracotta">{{ nav.selectedSub.value.name }}</span>
      </template>
      <template v-if="nav.showingAll.value">
        <span>›</span>
        <span class="font-medium text-terracotta">全部商品</span>
      </template>
    </nav>

    <p v-if="loading" class="text-taupe">載入中...</p>
    <p v-else-if="error" class="text-red-600">{{ error }}</p>
    <p v-else-if="products.length === 0" class="text-taupe">
      目前還沒有上架的商品,請到後台管理新增商品。
    </p>

    <template v-else>
      <!-- Top level: browse by category -->
      <div v-if="!nav.selectedTop.value && !nav.showingAll.value">
        <section v-if="featuredProducts.length" class="mb-14">
          <div class="mb-6 flex items-end justify-between">
            <h2 class="text-2xl font-bold text-brown">本週主打</h2>
            <RouterLink to="/featured" class="text-sm text-taupe underline-offset-4 hover:text-terracotta hover:underline">
              查看全部 →
            </RouterLink>
          </div>
          <div class="grid grid-cols-2 gap-4 md:grid-cols-4 md:gap-5">
            <RouterLink
              v-for="product in featuredProducts"
              :key="product.id"
              :to="{ name: 'product-detail', params: { slug: product.slug } }"
              class="group block overflow-hidden rounded-3xl border border-beige bg-white shadow-[0_4px_14px_rgba(180,140,110,0.14)] transition duration-300 hover:-translate-y-1 hover:rotate-1 hover:shadow-[0_10px_24px_rgba(180,140,110,0.24)]"
            >
              <div class="aspect-square bg-cream-dark">
                <img
                  v-if="product.primary_thumbnail || product.primary_image"
                  :src="imageUrl(product.primary_thumbnail ?? product.primary_image!)"
                  :alt="product.name"
                  loading="lazy"
                  class="h-full w-full object-cover"
                />
              </div>
              <div class="border-t-2 border-dashed border-terracotta/25 p-3">
                <p class="line-clamp-2 text-sm text-brown">{{ product.name }}</p>
                <p class="mt-1">
                  <PriceTag
                    :base-price="product.base_price"
                    :effective-price="product.effective_price"
                    :is-on-sale="product.is_on_sale"
                    :price-range="priceRange(product)"
                  />
                </p>
              </div>
            </RouterLink>
          </div>
        </section>

        <div id="categories" class="mb-6 flex scroll-mt-20 items-end justify-between">
          <h2 class="text-2xl font-bold text-brown">選擇分類</h2>
          <button
            type="button"
            class="text-sm text-taupe underline-offset-4 hover:text-terracotta hover:underline"
            @click="nav.selectAll()"
          >
            瀏覽全部商品 →
          </button>
        </div>
        <div class="grid grid-cols-2 gap-4 md:gap-5 lg:grid-cols-3">
          <button
            v-for="cat in visibleTopCategories"
            :key="cat.id"
            type="button"
            class="group block overflow-hidden rounded-3xl border border-beige bg-white text-left shadow-[0_4px_14px_rgba(180,140,110,0.14)] transition duration-300 hover:-translate-y-1 hover:rotate-1 hover:shadow-[0_10px_24px_rgba(180,140,110,0.24)]"
            @click="nav.selectTop(cat.slug)"
          >
            <div class="aspect-[4/3] bg-cream-dark">
              <img
                v-if="categoryThumbnail(cat.id)"
                :src="imageUrl(categoryThumbnail(cat.id)!)"
                :alt="cat.name"
                loading="lazy"
                class="h-full w-full object-cover"
              />
              <div v-else class="flex h-full items-center justify-center text-taupe">無圖片</div>
            </div>
            <div class="flex items-center justify-between border-t-2 border-dashed border-terracotta/25 px-3 py-3 md:px-4">
              <span class="text-base text-brown md:text-lg">{{ cat.name }}</span>
              <span aria-hidden="true" class="text-taupe transition group-hover:text-terracotta">→</span>
            </div>
          </button>
        </div>

        <div v-if="uncategorized.length" class="mt-10">
          <h2 class="mb-1 text-sm font-medium text-taupe">未分類商品</h2>
          <p class="mb-3 text-sm text-taupe">💡 點進商品可查看更多花色參考圖</p>
          <div class="grid grid-cols-2 gap-6 sm:grid-cols-3 md:grid-cols-4">
            <RouterLink
              v-for="product in uncategorized"
              :key="product.id"
              :to="{ name: 'product-detail', params: { slug: product.slug } }"
              class="group block overflow-hidden rounded-3xl border border-beige bg-white shadow-[0_4px_14px_rgba(180,140,110,0.14)] transition duration-300 hover:-translate-y-1 hover:rotate-1 hover:shadow-[0_10px_24px_rgba(180,140,110,0.24)]"
            >
              <div class="relative aspect-square bg-cream-dark">
                <img
                  v-if="product.primary_thumbnail || product.primary_image"
                  :src="imageUrl(product.primary_thumbnail ?? product.primary_image!)"
                  :alt="product.name"
                  loading="lazy"
                  class="h-full w-full object-cover"
                />
                <div v-else class="flex h-full items-center justify-center text-taupe">無圖片</div>
                <span
                  v-if="product.has_reference_images"
                  class="absolute right-2 top-2 rounded-full bg-sage/90 px-2 py-0.5 text-xs font-medium text-white shadow"
                >
                  有參考圖
                </span>
              </div>
              <div class="border-t-2 border-dashed border-terracotta/25"></div>
              <div class="p-3">
                <p class="truncate text-sm text-brown group-hover:text-terracotta">{{ product.name }}</p>
                <p class="mt-1">
                  <PriceTag
                    :base-price="product.base_price"
                    :effective-price="product.effective_price"
                    :is-on-sale="product.is_on_sale"
                    :price-range="priceRange(product)"
                  />
                </p>
                <p class="mt-0.5 text-xs text-taupe">
                  {{ product.requires_material === false ? '加購商品' : '訂製・需選布料' }}
                </p>
                <button
                  type="button"
                  class="mt-2 w-full rounded-full bg-terracotta px-3 py-1.5 text-xs font-medium text-white transition hover:bg-terracotta-dark"
                  @click.stop.prevent="addToOrderDraft(product)"
                >
                  {{ addedFlash[product.id] ? '已加入!' : '加入訂購清單' }}
                </button>
              </div>
            </RouterLink>
          </div>
        </div>
      </div>

      <!-- Category selected: show sub-category chips + filtered products -->
      <div v-else>
        <div v-if="visibleChildCategories.length" class="mb-6 flex flex-wrap gap-2">
          <button
            type="button"
            class="rounded-full border px-3 py-1 text-sm transition"
            :class="!nav.selectedSub.value ? 'border-terracotta bg-terracotta text-white' : 'border-beige text-taupe hover:border-terracotta hover:text-terracotta'"
            @click="nav.selectSub(null)"
          >
            全部
          </button>
          <button
            v-for="sub in visibleChildCategories"
            :key="sub.id"
            type="button"
            class="rounded-full border px-3 py-1 text-sm transition"
            :class="nav.selectedSub.value?.id === sub.id ? 'border-terracotta bg-terracotta text-white' : 'border-beige text-taupe hover:border-terracotta hover:text-terracotta'"
            @click="nav.selectSub(sub.slug)"
          >
            {{ sub.name }}
          </button>
        </div>

        <p v-if="visibleProducts.length" class="mb-4 text-sm text-taupe">
          💡 點進商品可查看更多花色參考圖
        </p>
        <p v-if="visibleProducts.length === 0" class="text-taupe">這個分類目前還沒有商品。</p>
        <div v-else class="grid grid-cols-2 gap-6 sm:grid-cols-3 md:grid-cols-4">
          <RouterLink
            v-for="product in visibleProducts"
            :key="product.id"
            :to="{ name: 'product-detail', params: { slug: product.slug } }"
            class="group block overflow-hidden rounded-3xl border border-beige bg-white shadow-[0_4px_14px_rgba(180,140,110,0.14)] transition duration-300 hover:-translate-y-1 hover:rotate-1 hover:shadow-[0_10px_24px_rgba(180,140,110,0.24)]"
          >
            <div class="relative aspect-square bg-cream-dark">
              <img
                v-if="product.primary_thumbnail || product.primary_image"
                :src="imageUrl(product.primary_thumbnail ?? product.primary_image!)"
                :alt="product.name"
                loading="lazy"
                class="h-full w-full object-cover"
              />
              <div v-else class="flex h-full items-center justify-center text-taupe">無圖片</div>
              <span
                v-if="product.has_reference_images"
                class="absolute right-2 top-2 rounded-full bg-sage/90 px-2 py-0.5 text-xs font-medium text-white shadow"
              >
                有參考圖
              </span>
            </div>
            <div class="border-t-2 border-dashed border-terracotta/25"></div>
            <div class="p-3">
              <p class="truncate text-sm text-brown group-hover:text-terracotta">{{ product.name }}</p>
              <p class="mt-1">
                <PriceTag
                  :base-price="product.base_price"
                  :effective-price="product.effective_price"
                  :is-on-sale="product.is_on_sale"
                  :price-range="priceRange(product)"
                />
              </p>
              <p class="mt-0.5 text-xs text-taupe">
                {{ product.requires_material === false ? '加購商品' : '訂製・需選布料' }}
              </p>
              <button
                type="button"
                class="mt-2 w-full rounded-full bg-terracotta px-3 py-1.5 text-xs font-medium text-white transition hover:bg-terracotta-dark"
                @click.stop.prevent="addToOrderDraft(product)"
              >
                {{ addedFlash[product.id] ? '已加入!' : '加入訂購清單' }}
              </button>
            </div>
          </RouterLink>
        </div>
      </div>
    </template>
  </main>
  </div>
</template>

// SPDX-License-Identifier: Apache-2.0
#include "vos_tree_image.h"

struct key_range {
    uint64_t lower;
    uint64_t upper;
    int has_lower;
    int has_upper;
};

struct tree_walk {
    const struct vos_tree_image *image;
    uint64_t key;
    uint64_t value;
    uint32_t remaining;
    int found;
    int path_only;
};

static int within(const struct key_range *range, uint64_t key, int strict_lower)
{
    return (!range->has_lower ||
            (strict_lower ? key > range->lower : key >= range->lower)) &&
           (!range->has_upper || key < range->upper);
}

struct walk_frame {
    struct vos_node node;
    struct key_range range;
    uint64_t id;
    uint32_t route;
    uint32_t next_child; /* Zero on arrival, positive when resuming a branch. */
    int selected;
};

static int admit_node(struct tree_walk *walk, struct walk_frame *frame, uint32_t height)
{
    const struct vos_tree_image *image = walk->image;
    const uint64_t id = frame->id;
    if (walk->remaining == 0u || id >= image->geometry.arena_nodes) {
        return 0;
    }
    --walk->remaining;
    struct vos_node *node = &frame->node;
    if (!vos_node_decode(&image->geometry, id, image->generations[(size_t)id],
                         image->bytes + (size_t)id * image->geometry.block_bytes,
                         image->geometry.block_bytes, node)) {
        return 0;
    }
    if (node->kind == VOS_NODE_LEAF) {
        if (height != 0u) {
            return 0;
        }
        for (uint32_t i = 0u; i < node->count; ++i) {
            if ((i != 0u && node->keys[i - 1u] >= node->keys[i]) ||
                !within(&frame->range, node->keys[i], 0)) {
                return 0;
            }
            if (frame->selected && node->keys[i] == walk->key) {
                walk->found = 1;
                walk->value = node->values[i];
            }
        }
        return 1;
    }
    if (height == 0u) {
        return 0;
    }
    struct key_range separators = frame->range;
    for (uint32_t i = 0u; i + 1u < node->count; ++i) {
        if (!within(&separators, node->keys[i], 1)) {
            return 0;
        }
        separators.lower = node->keys[i];
        separators.has_lower = 1;
    }
    uint32_t route = 0u;
    while (route + 1u < node->count && node->keys[route] <= walk->key) {
        ++route;
    }
    frame->route = route;
    if (walk->path_only) {
        frame->next_child = route;
    }
    return 1;
}

static int walk_tree(struct tree_walk *walk, uint64_t root, uint32_t height)
{
    /* The checked height bounds the number of simultaneously live frames. */
    struct walk_frame frames[VOS_TREE_MAX_DEPTH + 1u];
    frames[0].range = (struct key_range){0};
    frames[0].id = root;
    frames[0].selected = 1;
    frames[0].next_child = 0u;
    uint32_t depth = 0u;
    for (;;) {
        struct walk_frame *frame = &frames[depth];
        if (frame->next_child == 0u && !admit_node(walk, frame, height - depth)) {
            return 0;
        }
        const struct vos_node *node = &frame->node;
        if (node->kind == VOS_NODE_LEAF || frame->next_child == node->count) {
            if (depth == 0u) {
                return 1;
            }
            --depth;
            continue;
        }
        const uint32_t index = frame->next_child;
        struct walk_frame *child = &frames[depth + 1u];
        child->range = frame->range;
        child->id = node->values[index];
        child->selected = frame->selected && index == frame->route;
        child->next_child = 0u;
        if (index != 0u) {
            child->range.lower = node->keys[index - 1u];
            child->range.has_lower = 1;
        }
        if (index + 1u < node->count) {
            child->range.upper = node->keys[index];
            child->range.has_upper = 1;
        }
        frame->next_child = walk->path_only ? node->count : index + 1u;
        ++depth;
    }
}

static int lookup_with_mode(const struct vos_tree_image *image,
                            const struct vos_tree_limits *limits,
                            uint64_t root, uint64_t key, int path_only,
                            uint64_t *output)
{
    struct tree_walk walk;
    if (image == NULL || limits == NULL || output == NULL ||
        image->bytes == NULL || image->generations == NULL ||
        image->geometry.fan < 2u || image->geometry.fan > VOS_NODE_MAX_FAN ||
        image->geometry.block_bytes < VOS_NODE_HEADER_BYTES + 16u * image->geometry.fan ||
        image->geometry.arena_nodes == 0u || root >= image->geometry.arena_nodes ||
        image->length % image->geometry.block_bytes != 0u ||
        image->length / image->geometry.block_bytes != image->geometry.arena_nodes ||
        image->generation_count != image->geometry.arena_nodes ||
        limits->height > limits->depth_limit || limits->depth_limit > VOS_TREE_MAX_DEPTH ||
        limits->visit_limit == 0u || limits->visit_limit > VOS_TREE_MAX_VISITS) {
        return VOS_TREE_REFUSED;
    }
    walk.image = image;
    walk.key = key;
    walk.value = 0u;
    walk.remaining = limits->visit_limit;
    walk.found = 0;
    walk.path_only = path_only;
    if (!walk_tree(&walk, root, limits->height)) {
        return VOS_TREE_REFUSED;
    }
    if (!walk.found) {
        return VOS_TREE_MISSING;
    }
    *output = walk.value;
    return VOS_TREE_FOUND;
}

int vos_tree_lookup(const struct vos_tree_image *image,
                    const struct vos_tree_limits *limits,
                    uint64_t root, uint64_t key, uint64_t *output)
{
    return lookup_with_mode(image, limits, root, key, 0, output);
}

int vos_tree_lookup_path(const struct vos_tree_image *image,
                         const struct vos_tree_limits *limits,
                         uint64_t root, uint64_t key, uint64_t *output)
{
    return lookup_with_mode(image, limits, root, key, 1, output);
}

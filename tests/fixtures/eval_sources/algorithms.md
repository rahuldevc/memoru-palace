# Algorithms Reference

## Binary Search
Binary search requires a sorted collection. It compares the target with the middle element and discards half of the remaining interval after each comparison. Its worst-case time complexity is O(log n). An iterative implementation uses O(1) auxiliary space.

## Merge Sort and Quicksort
Merge sort recursively divides the input into halves and merges sorted subarrays. Its time complexity is O(n log n) in the best, average, and worst cases. Merge sort is stable and normally requires O(n) auxiliary space.

Quicksort partitions elements around a selected pivot. Its average time complexity is O(n log n), but consistently unbalanced partitions produce O(n²) worst-case time. Typical array implementations sort in place apart from recursion stack space.

## Graph Traversal
Breadth-first search uses a queue and finds shortest paths measured by edge count in an unweighted graph. Depth-first search uses a stack, either explicitly or through recursion. With adjacency lists, both traversals take O(V + E) time.

Dijkstra's algorithm computes single-source shortest paths when every edge weight is non-negative. With adjacency lists and a binary min-priority queue, its time complexity is O((V + E) log V).

## Dynamic Programming and Hashing
Dynamic programming applies when a problem has overlapping subproblems and optimal substructure. Memoization is the top-down approach that caches recursive results. Tabulation is the bottom-up approach that fills a table iteratively.

A hash table offers O(1) average-case lookup when keys are distributed well. Collisions can be handled by separate chaining or by open addressing.

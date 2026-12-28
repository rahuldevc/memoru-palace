# Database Systems Reference

## Transactions
A database transaction is a logical unit of work. ACID stands for atomicity, consistency, isolation, and durability. Atomicity means all operations commit or none do. Durability means committed changes survive crashes.

Isolation levels trade consistency for concurrency. Read committed prevents dirty reads. Repeatable read also prevents non-repeatable reads. Serializable provides the strongest standard isolation by making concurrent transactions behave as if executed serially.

## Indexes
A B-tree index keeps keys ordered and supports equality lookups, range queries, and ordered scans. An index can speed reads but adds storage and write-maintenance cost. A composite index follows its leftmost column order, so an index on (department, salary) directly supports queries beginning with department.

## Normalization and Joins
First normal form requires atomic column values. Second normal form removes partial dependencies on part of a composite key. Third normal form removes transitive dependencies on non-key attributes. Normalization reduces update anomalies, while deliberate denormalization may improve read performance.

An inner join returns matching rows from both inputs. A left outer join returns every row from the left input and matching rows from the right, using nulls when no right-side match exists.

## Recovery and Distribution
Write-ahead logging records a change in the log before the changed data page is written. This ordering supports crash recovery. A checkpoint limits how far recovery must scan through the log.

Replication maintains copies of data on multiple nodes and can improve availability and read scale. Sharding partitions different subsets of data across nodes and is used to scale storage and write throughput.

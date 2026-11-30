import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.io.*;
import org.apache.lucene.analysis.*;
import org.apache.lucene.analysis.standard.StandardAnalyzer;
import org.apache.lucene.document.*;
import org.apache.lucene.index.*;
import org.apache.lucene.search.similarities.BM25Similarity;
import org.apache.lucene.store.FSDirectory;

/**
 * R240: retained Lucene bytes for TimIR's schema at each cutoff.
 *
 * This measures the Lucene segment files that TimIR itself would hold for the active
 * snapshot at a cutoff: one document per retained path with a non-stored content field
 * and a stored name field, BM25(1.2,0.75) with discountOverlaps disabled, exactly as
 * upstream configures its searcher. It does NOT include the MonetDB dictionary,
 * postings and version tables that the upstream service also needs, so it is a lower
 * bound on TimIR's complete retained storage, not an estimate of it.
 */
public class LuceneStorage {
    public static void main(String[] args) throws Exception {
        Path events = Paths.get(args[0]), out = Paths.get(args[1]);
        int[] cuts = Arrays.stream(args[2].split(",")).mapToInt(Integer::parseInt).toArray();
        Files.createDirectories(out);
        List<String[]> rows = new ArrayList<>();
        List<String> names = new ArrayList<>();
        try (BufferedReader br = Files.newBufferedReader(events, StandardCharsets.UTF_8)) {
            String line;
            while ((line = br.readLine()) != null) {
                String[] f = line.split("\t", -1);
                rows.add(f);
            }
        }
        try (PrintWriter w = new PrintWriter(Files.newBufferedWriter(out.resolve("lucene-storage.tsv")))) {
            w.println("cutoff\tdocuments\tindex_bytes");
            for (int cut : cuts) {
                TreeMap<String, String> active = new TreeMap<>();
                for (String[] f : rows) {
                    if (Integer.parseInt(f[0]) > cut) break;
                    active.put(new String(Base64.getDecoder().decode(f[1]), StandardCharsets.UTF_8),
                               new String(Base64.getDecoder().decode(f[2]), StandardCharsets.UTF_8));
                }
                Path dir = out.resolve("index_" + cut);
                try (Analyzer analyzer = new StandardAnalyzer()) {
                    BM25Similarity sim = new BM25Similarity(1.2f, 0.75f);
                    sim.setDiscountOverlaps(false);
                    try (FSDirectory d = FSDirectory.open(dir)) {
                        IndexWriterConfig cfg = new IndexWriterConfig(analyzer);
                        cfg.setSimilarity(sim);
                        cfg.setUseCompoundFile(true);
                        try (IndexWriter iw = new IndexWriter(d, cfg)) {
                            for (Map.Entry<String, String> e : active.entrySet()) {
                                Document doc = new Document();
                                doc.add(new TextField("content", e.getValue(), Field.Store.NO));
                                doc.add(new StoredField("name", e.getKey()));
                                iw.addDocument(doc);
                            }
                            iw.forceMerge(1);
                        }
                    }
                }
                long bytes = 0;
                try (DirectoryStream<Path> ds = Files.newDirectoryStream(dir)) {
                    for (Path p : ds) bytes += Files.size(p);
                }
                w.println(cut + "\t" + active.size() + "\t" + bytes);
            }
        }
    }
}
